"""Tests for automatic work timers and overdue alerts to the admin."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

TMP_DIR = tempfile.mkdtemp(prefix="axitex_timer_test_")
os.environ["AXITEX_DB_PATH"] = os.path.join(TMP_DIR, "timer_test.db")
os.environ["AXITEX_UPLOAD_DIR"] = os.path.join(TMP_DIR, "uploads")
os.environ["AXITEX_SEED_DEMO"] = "1"
os.environ["AXITEX_ADMIN_PASSWORD"] = ""
os.environ["AXITEX_TEAM_INITIAL_PASSWORD"] = ""

from app import AxitexPythonServer  # noqa: E402
import py_app.db as db_module  # noqa: E402
from py_app.db import get_conn, init_db  # noqa: E402
from py_app.work_timer import ensure_timer_tables, run_timer_sweep, working_hours_between  # noqa: E402

WS = "ws-axitex"
TASK = "t-206"  # seeded task assigned to Anik, project p-portal


def at(day_offset: int, hour: int) -> datetime:
    """A moment in the week of Monday 7 Dec 2026 (day_offset 0 = Monday)."""
    return datetime(2026, 12, 7 + day_offset, hour, 0, 0)


class TestWorkingHours(unittest.TestCase):
    def test_weekdays_count_weekends_do_not(self) -> None:
        self.assertAlmostEqual(working_hours_between(at(0, 0), at(1, 0)), 8.0)    # Monday, full day
        self.assertAlmostEqual(working_hours_between(at(0, 0), at(0, 12)), 4.0)   # half a day
        self.assertAlmostEqual(working_hours_between(at(4, 12), at(7, 12)), 8.0)  # Fri noon -> Mon noon = 4h + 4h
        self.assertAlmostEqual(working_hours_between(at(5, 0), at(7, 0)), 0.0)    # Saturday + Sunday
        self.assertEqual(working_hours_between(at(1, 0), at(0, 0)), 0.0)          # reversed range


class TestWorkTimer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Use this module's own database even when another test module (imported first) already fixed DB_PATH.
        cls._old_db_path = db_module.DB_PATH
        db_module.DB_PATH = os.path.join(TMP_DIR, "timer_test.db")
        os.makedirs(TMP_DIR, exist_ok=True)
        init_db()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AxitexPythonServer)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        code, res = cls.req("POST", "/api/auth/setup", {"admin_password": "AdminPassword123!", "team_password": "TeamPassword123!"})
        assert code == 201, res
        cls.admin_token = res["token"]
        cls.admin_id = res["user"]["id"]
        _, anik = cls.req("POST", "/api/auth/login", {"login_id": "anik.mandal", "password": "TeamPassword123!"})
        cls.anik_token = anik["token"]
        _, sub = cls.req("POST", "/api/auth/login", {"login_id": "subham.kumar", "password": "TeamPassword123!"})
        cls.subham_token = sub["token"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        db_module.DB_PATH = cls._old_db_path
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    @classmethod
    def req(cls, method, path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(cls.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode() or "{}")
        except urllib.error.HTTPError as he:
            return he.code, json.loads(he.read().decode() or "{}")

    def setUp(self) -> None:
        conn = get_conn()
        ensure_timer_tables(conn)
        conn.commit()
        conn.close()

    def _set_task(self, conn, **fields) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE tasks SET {sets} WHERE id = ?", (*fields.values(), TASK))
        conn.commit()

    def _alerts(self, conn) -> list:
        return conn.execute(
            "SELECT member_id FROM notifications WHERE event_type = 'timer_overdue' AND link_id = ? ORDER BY created_at",
            (TASK,),
        ).fetchall()

    def test_timer_lifecycle_and_single_admin_alert(self) -> None:
        conn = get_conn()
        try:
            sub_code, _ = self.req("POST", "/api/notifications/push-subscribe", {
                "endpoint": f"browser://local/{self.admin_id}"
            }, token=self.admin_token)
            self.assertEqual(sub_code, 201)

            # Task handed to Anik and moved to In Progress on Monday 00:00: 8h allowed, only 40% done
            self._set_task(conn, status="in_progress", progress=40, estimated_hours=8, assignee_id="m-anik", updated_at="2026-12-07T00:00:00Z")
            run_timer_sweep(conn, WS, now=at(0, 0))  # first sweep creates the timer
            row = conn.execute("SELECT * FROM task_work_timers WHERE task_id = ?", (TASK,)).fetchone()
            self.assertEqual(row["status"], "running")
            self.assertEqual(row["assignee_id"], "m-anik")

            run_timer_sweep(conn, WS, now=at(0, 10))  # 3.3h of 8h: on track, no alert
            self.assertEqual(len(self._alerts(conn)), 0)

            code, res = self.req("GET", "/api/work-timers?project_id=p-portal", token=self.admin_token)
            self.assertEqual(code, 200)
            mine = next(t for t in res["timers"] if t["task_id"] == TASK)
            self.assertIn(mine["health"], {"on_track", "at_risk", "overdue", "time_over_ok"})  # API evaluates at real "now"
            self.assertEqual(res["scope"], "all")

            run_timer_sweep(conn, WS, now=at(0, 20))  # 6.7h used (over 80%), progress below 70%: at risk, no alert yet
            self.assertEqual(len(self._alerts(conn)), 0)

            sent = run_timer_sweep(conn, WS, now=at(1, 2))  # 8.7h used >= 8h and 40% < 70%: alert admins
            self.assertGreaterEqual(len(sent), 1)
            recipients = {r["member_id"] for r in self._alerts(conn)}
            self.assertIn(self.admin_id, recipients)
            self.assertNotIn("m-anik", recipients)

            before = len(self._alerts(conn))
            run_timer_sweep(conn, WS, now=at(1, 6))  # still overdue: no duplicate alert
            self.assertEqual(len(self._alerts(conn)), before)

            # Email was queued for the admin through the normal notification pipeline
            channels = {r["channel"] for r in conn.execute(
                "SELECT d.channel FROM notification_deliveries d JOIN notifications n ON n.id = d.notification_id "
                "WHERE n.event_type = 'timer_overdue' AND n.member_id = ?", (self.admin_id,)).fetchall()}
            self.assertIn("email", channels)
            self.assertIn("push", channels)
        finally:
            conn.close()

    def test_progress_at_or_above_70_never_alerts(self) -> None:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM task_work_timers WHERE task_id = ?", (TASK,))
            conn.execute("DELETE FROM notifications WHERE event_type = 'timer_overdue'")
            self._set_task(conn, status="in_progress", progress=70, estimated_hours=4, assignee_id="m-anik", updated_at="2026-12-07T00:00:00Z")
            run_timer_sweep(conn, WS, now=at(0, 0))
            run_timer_sweep(conn, WS, now=at(3, 12))  # far past the allowed time, but 70% done
            self.assertEqual(len(self._alerts(conn)), 0)
        finally:
            conn.close()

    def test_pause_reset_and_rearm(self) -> None:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM task_work_timers WHERE task_id = ?", (TASK,))
            conn.execute("DELETE FROM notifications WHERE event_type = 'timer_overdue'")
            self._set_task(conn, status="in_progress", progress=20, estimated_hours=8, assignee_id="m-anik", updated_at="2026-12-07T00:00:00Z")
            run_timer_sweep(conn, WS, now=at(0, 0))

            # Moved to review after 12 wall-hours (4 working hours): the clock stops
            self._set_task(conn, status="review", updated_at="2026-12-07T12:00:00Z")
            run_timer_sweep(conn, WS, now=at(0, 13))
            row = conn.execute("SELECT * FROM task_work_timers WHERE task_id = ?", (TASK,)).fetchone()
            self.assertEqual(row["status"], "paused")
            self.assertAlmostEqual(row["used_before"], 4.0, places=1)
            run_timer_sweep(conn, WS, now=at(5, 0))  # days later: nothing accrues, no alert
            self.assertEqual(len(self._alerts(conn)), 0)

            # Back to In Progress for a different person: the new assignee's clock starts from zero
            self._set_task(conn, status="in_progress", assignee_id="m-vidushi", updated_at="2026-12-14T00:00:00Z")
            run_timer_sweep(conn, WS, now=datetime(2026, 12, 14, 0, 0, 0))
            row = conn.execute("SELECT * FROM task_work_timers WHERE task_id = ?", (TASK,)).fetchone()
            self.assertEqual(row["assignee_id"], "m-vidushi")
            self.assertEqual(row["status"], "running")
            self.assertEqual(row["used_before"], 0)

            # Over time -> one alert; raising the estimate re-arms it, and a second overrun alerts again
            run_timer_sweep(conn, WS, now=datetime(2026, 12, 15, 2, 0, 0))
            first = len(self._alerts(conn))
            self.assertGreater(first, 0)
            self._set_task(conn, estimated_hours=16)
            run_timer_sweep(conn, WS, now=datetime(2026, 12, 15, 3, 0, 0))
            self.assertIsNone(conn.execute("SELECT alerted_at FROM task_work_timers WHERE task_id = ?", (TASK,)).fetchone()["alerted_at"])
            run_timer_sweep(conn, WS, now=datetime(2026, 12, 17, 0, 0, 0))
            self.assertGreater(len(self._alerts(conn)), first)
        finally:
            conn.close()

    def test_members_only_see_their_own_timers(self) -> None:
        conn = get_conn()
        try:
            conn.execute("DELETE FROM task_work_timers WHERE task_id = ?", (TASK,))
            self._set_task(conn, status="in_progress", progress=10, estimated_hours=8, assignee_id="m-anik", updated_at="2026-12-07T00:00:00Z")
            run_timer_sweep(conn, WS, now=at(0, 0))
        finally:
            conn.close()
        code, mine = self.req("GET", "/api/work-timers", token=self.anik_token)
        self.assertEqual(code, 200)
        self.assertIn(TASK, [t["task_id"] for t in mine["timers"]])
        self.assertEqual(mine["scope"], "mine")
        code, theirs = self.req("GET", "/api/work-timers", token=self.subham_token)
        self.assertEqual(code, 200)
        self.assertEqual(theirs["scope"], "mine")
        self.assertNotIn(TASK, [t["task_id"] for t in theirs["timers"]])
        code, _ = self.req("GET", "/api/work-timers")
        self.assertEqual(code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
