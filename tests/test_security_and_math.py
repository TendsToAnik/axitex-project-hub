"""Comprehensive unit and security integration tests (#13-#24)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from py_app.metrics import (  # noqa: E402
    compute_capacity_analytics,
    compute_project_metrics,
    compute_task_rollup_progress,
    is_task_eligible,
)


class TestFormulaMathEdgeCases(unittest.TestCase):
    """Unit tests covering progress, forecast, milestones, and rolling capacity math (#15, #21, #22)."""

    def test_ai_service_reexports_offline_api(self) -> None:
        from py_app.ai_service import AxitexAIClient, ask_axitex_ai, get_ai_status

        self.assertTrue(callable(AxitexAIClient))
        self.assertTrue(callable(ask_axitex_ai))
        self.assertTrue(get_ai_status()["configured"])

    def test_zero_estimates_milestones_cancelled_and_archived(self) -> None:
        tasks = [
            {"id": "t1", "status": "completed", "progress": 100, "estimated_hours": 20.0, "is_milestone": 0, "archived_at": None},
            {"id": "t2", "status": "in_progress", "progress": 50, "estimated_hours": 10.0, "is_milestone": 0, "archived_at": None},
            {"id": "t3", "status": "planned", "progress": 0, "estimated_hours": 0.0, "is_milestone": 1, "archived_at": None},
            {"id": "t4", "status": "cancelled", "progress": 0, "estimated_hours": 100.0, "is_milestone": 0, "archived_at": None},
            {"id": "t5", "status": "completed", "progress": 100, "estimated_hours": 40.0, "is_milestone": 0, "archived_at": "2026-01-01T00:00:00Z"},
        ]
        eligible = [t for t in tasks if is_task_eligible(t)]
        self.assertEqual([t["id"] for t in eligible], ["t1", "t2", "t3"])

        proj = {"id": "p1", "estimated_effort_hours": 60.0}
        # Only submitted + approved timesheets count; draft/returned excluded (#19)
        timesheets = [
            {"project_id": "p1", "task_id": "t1", "hours": 10.0, "status": "approved"},  # finished 20h work in 10h -> ratio 0.5
            {"project_id": "p1", "task_id": "t2", "hours": 6.0, "status": "submitted"},
            {"project_id": "p1", "task_id": "t2", "hours": 99.0, "status": "draft"},
            {"project_id": "p1", "task_id": "t2", "hours": 50.0, "status": "returned"},
        ]
        pm = compute_project_metrics(proj, tasks, timesheets, [])
        # Eligible tasks count = 3 (t1 completed, t2 in_progress, t3 planned milestone)
        self.assertEqual(pm["task_count"], 3)
        self.assertEqual(pm["completed_count"], 1)
        # Effort-weighted progress over weighted tasks (t1=20@100% + t2=10@50% = 25 / 30 = 83%)
        self.assertEqual(pm["progress"], 83)
        # Actual hours excludes draft & returned
        self.assertEqual(pm["logged_hours"], 16.0)
        # Forecast EAC = Actual logged (16.0h) + Open remaining est on unfinished tasks (10*(1-0.5) = 5.0h) = 21.0h
        self.assertEqual(pm["forecast_effort_hours"], 21.0)

    def test_zero_baseline_forecast_and_rollup(self) -> None:
        # Zero baseline estimate project + incomplete work stays safe without div-by-zero
        pm = compute_project_metrics(
            {"id": "p0", "estimated_effort_hours": 0.0},
            [{"id": "t1", "status": "planned", "progress": 0, "estimated_hours": 0.0}],
            [],
            [],
        )
        self.assertEqual(pm["progress"], 0)
        self.assertEqual(pm["forecast_effort_hours"], 0.0)
        self.assertEqual(pm["remaining_effort_hours"], 0.0)

        # Rollup combining subtask effort + checklist effort_weight
        pct = compute_task_rollup_progress(
            [{"estimated_hours": 8, "progress": 50}, {"estimated_hours": 4, "progress": 100}],
            [{"effort_weight": 4, "is_done": 1}, {"effort_weight": 4, "is_done": 0}],
        )
        # Earned: 8*0.5 + 4*1.0 + 4*1.0 + 4*0 = 12 / 20 = 60%
        self.assertEqual(pct, 60)
        self.assertIsNone(compute_task_rollup_progress([], []))

    def test_rolling_capacity_holidays_and_leaves(self) -> None:
        ref = date(2027, 3, 10)  # Wednesday; ISO week is Mon 2027-03-08 .. Sun 2027-03-14
        team = [
            {"id": "m1", "name": "Dev One", "role": "Developer", "initials": "DO", "avatar_bg": "#111", "capacity_hours": 40, "region_code": "US"},
        ]
        allocations = [
            {"id": "a1", "member_id": "m1", "project_id": "p1", "daily_hours": 6.0, "start_date": "2027-03-01", "end_date": "2027-03-31", "work_days": "1,2,3,4,5"},
        ]
        timesheets = [
            {"member_id": "m1", "project_id": "p1", "hours": 6.0, "work_date": "2027-03-08", "status": "submitted"},
            {"member_id": "m1", "project_id": "p1", "hours": 8.0, "work_date": "2027-03-09", "status": "draft"},  # ignored!
        ]
        holidays = [
            {"region_code": "GLOBAL", "holiday_date": "2027-03-10", "name": "Company Day"},
        ]
        leaves = [
            {"member_id": "m1", "start_date": "2027-03-11", "end_date": "2027-03-11", "hours_per_day": 8.0, "status": "approved"},
            {"member_id": "m1", "start_date": "2027-03-12", "end_date": "2027-03-12", "hours_per_day": 8.0, "status": "pending"},  # ignored!
        ]
        cap = compute_capacity_analytics(
            team=team,
            projects=[{"id": "p1", "code": "P-1", "name": "Alpha", "client": "Acme", "color": "#8B1E20", "status": "active", "budget_hours": 100}],
            allocations=allocations,
            timesheets=timesheets,
            holidays=holidays,
            leaves=leaves,
            regional_calendars=[],
            reference_date=ref,
        )
        ov = cap["overview"]
        self.assertEqual(ov["today_date"], "2027-03-10")
        self.assertEqual(cap["window_dates"][0]["date"], "2027-03-08")
        self.assertEqual(cap["window_dates"][-1]["date"], "2027-03-14")
        # 5 Mon-Fri days * 8h = 40h - 8h GLOBAL holiday - 8h approved leave = 24h net capacity!
        self.assertEqual(ov["total_capacity_hours"], 24.0)
        # Only Mon (6h) counted from submitted timesheets; draft on Tue excluded
        self.assertEqual(ov["total_actual_hours"], 6.0)
        # Planned = 5 weekdays * 6h = 30h -> flagged as Over-Allocated because Wed/Thu effective cap is 0h
        self.assertEqual(ov["total_planned_hours"], 30.0)
        self.assertEqual(ov["overallocated_members"], 1)


class TestSecurityHardening(unittest.TestCase):
    """Zero-seed first-run wizard, IDOR/RBAC matrix, audit immutability, archive/locks/retention, rules, and delta API."""

    tmp_dir: str
    prev_db_path: str
    prev_env_db: str | None
    prev_env_up: str | None
    prev_env_seed: str | None
    server: ThreadingHTTPServer
    thread: threading.Thread
    base_url: str
    admin_token: str
    pm_token: str
    approver_token: str
    dev_token: str
    ro_token: str
    outsider_token: str
    proj_a: str
    proj_b: str

    @classmethod
    def setUpClass(cls) -> None:
        import py_app.db as db_mod
        from app import AxitexPythonServer

        cls.tmp_dir = tempfile.mkdtemp(prefix="axitex_sec_")
        cls.prev_db_path = db_mod.DB_PATH
        cls.prev_env_db = os.environ.get("AXITEX_DB_PATH")
        cls.prev_env_up = os.environ.get("AXITEX_UPLOAD_DIR")
        cls.prev_env_seed = os.environ.get("AXITEX_SEED_DEMO")

        new_db = os.path.join(cls.tmp_dir, "sec_clean.db")
        os.environ["AXITEX_DB_PATH"] = new_db
        os.environ["AXITEX_UPLOAD_DIR"] = os.path.join(cls.tmp_dir, "uploads")
        os.environ.pop("AXITEX_SEED_DEMO", None)  # ZERO-SEED CLEAN MODE (#17)
        db_mod.DB_PATH = new_db

        db_mod.init_db()

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AxitexPythonServer)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        # Verify clean zero-seed first-run state (#17)
        c_st, st = cls.req("GET", "/api/auth/status")
        assert c_st == 200
        assert st["initialized"] is False
        assert st["demoMode"] is False
        assert st["accounts"] == []
        assert st["adminLoginId"] == ""

        # Reject old hardcoded demo login on clean DB
        c_bad, _ = cls.req("POST", "/api/auth/login", {"login_id": "abhrajyoti.sarkar", "password": "anything"})
        assert c_bad == 401

        # Real Admin First-Run Wizard (#17)
        c_wiz, wiz = cls.req("POST", "/api/auth/setup", {
            "admin_name": "Alex Rivera",
            "admin_login_id": "alex.rivera",
            "admin_email": "alex@acme.test",
            "workspace_name": "Acme Delivery",
            "admin_password": "StrongAdminPassword99!",
        })
        assert c_wiz == 201, f"Wizard failed: {wiz}"
        cls.admin_token = wiz["token"]
        cls.admin_id = wiz["user"]["id"]

        # Create 2 projects inside Acme Delivery
        today = date.today()
        _, pa = cls.req("POST", "/api/projects", {
            "name": "Project Alpha", "code": "ALP-1",
            "start_date": today.isoformat(), "end_date": (today + timedelta(days=30)).isoformat(),
            "estimated_effort_hours": 100, "member_ids": [cls.admin_id],
        }, token=cls.admin_token)
        cls.proj_a = pa["id"]

        _, pb = cls.req("POST", "/api/projects", {
            "name": "Project Beta", "code": "BET-2",
            "start_date": today.isoformat(), "end_date": (today + timedelta(days=30)).isoformat(),
            "estimated_effort_hours": 100, "member_ids": [cls.admin_id],
        }, token=cls.admin_token)
        cls.proj_b = pb["id"]

        # Create PM & Approver via /api/admin/users; create Dev via invite flow (#18)
        _, pm_u = cls.req("POST", "/api/admin/users", {
            "login_id": "pm.user", "name": "PM User", "email": "pm@acme.test",
            "password": "Password123!", "role_id": "project_manager",
        }, token=cls.admin_token)
        cls.pm_id = pm_u["member_id"]

        _, app_u = cls.req("POST", "/api/admin/users", {
            "login_id": "fin.user", "name": "Finance Approver", "email": "fin@acme.test",
            "password": "Password123!", "role_id": "approver",
        }, token=cls.admin_token)
        cls.approver_id = app_u["member_id"]

        _, inv_dev = cls.req("POST", "/api/admin/users/invite", {
            "email": "dev@acme.test", "name": "Dev User", "login_id": "dev.user", "role_id": "team_member",
        }, token=cls.admin_token)
        c_acc, acc_dev = cls.req("POST", "/api/invites/accept", {
            "token": inv_dev["invite_token"], "login_id": "dev.user", "name": "Dev User", "password": "Password123!",
        })
        assert c_acc == 201, f"Invite accept failed: {acc_dev}"
        cls.dev_id = acc_dev["user"]["id"]
        cls.dev_token = acc_dev["token"]

        _, ro_u = cls.req("POST", "/api/admin/users", {
            "login_id": "ro.user", "name": "Read Only", "email": "ro@acme.test",
            "password": "Password123!", "role_id": "read_only",
        }, token=cls.admin_token)
        cls.ro_id = ro_u["member_id"]

        _, out_u = cls.req("POST", "/api/admin/users", {
            "login_id": "outsider.user", "name": "Outsider", "email": "out@acme.test",
            "password": "Password123!", "role_id": "team_member",
        }, token=cls.admin_token)
        cls.outsider_id = out_u["member_id"]

        # Assign project memberships carefully:
        # dev_user -> proj_a ONLY; approver -> proj_a + designated proj_a approver; pm -> both; ro -> proj_a ONLY; outsider -> NEITHER
        cls.req("PUT", f"/api/admin/users/{cls.pm_id}/projects", {"project_ids": [cls.proj_a, cls.proj_b]}, token=cls.admin_token)
        cls.req("PUT", f"/api/admin/users/{cls.dev_id}/projects", {"project_ids": [cls.proj_a]}, token=cls.admin_token)
        cls.req("PUT", f"/api/admin/users/{cls.ro_id}/projects", {"project_ids": [cls.proj_a]}, token=cls.admin_token)
        cls.req("PUT", f"/api/admin/users/{cls.approver_id}/projects", {"project_ids": [cls.proj_a]}, token=cls.admin_token)
        cls.req("PATCH", f"/api/projects/{cls.proj_a}", {"approver_id": cls.approver_id}, token=cls.admin_token)

        _, l_pm = cls.req("POST", "/api/auth/login", {"login_id": "pm.user", "password": "Password123!"})
        _, l_app = cls.req("POST", "/api/auth/login", {"login_id": "fin.user", "password": "Password123!"})
        _, l_ro = cls.req("POST", "/api/auth/login", {"login_id": "ro.user", "password": "Password123!"})
        _, l_out = cls.req("POST", "/api/auth/login", {"login_id": "outsider.user", "password": "Password123!"})
        cls.pm_token = l_pm["token"]
        cls.approver_token = l_app["token"]
        cls.ro_token = l_ro["token"]
        cls.outsider_token = l_out["token"]

    @classmethod
    def tearDownClass(cls) -> None:
        import py_app.db as db_mod

        cls.server.shutdown()
        cls.server.server_close()
        db_mod.DB_PATH = cls.prev_db_path
        if cls.prev_env_db is None:
            os.environ.pop("AXITEX_DB_PATH", None)
        else:
            os.environ["AXITEX_DB_PATH"] = cls.prev_env_db
        if cls.prev_env_up is None:
            os.environ.pop("AXITEX_UPLOAD_DIR", None)
        else:
            os.environ["AXITEX_UPLOAD_DIR"] = cls.prev_env_up
        if cls.prev_env_seed is None:
            os.environ.pop("AXITEX_SEED_DEMO", None)
        else:
            os.environ["AXITEX_SEED_DEMO"] = cls.prev_env_seed
        shutil.rmtree(cls.tmp_dir, ignore_errors=True)

    @classmethod
    def req(
        cls,
        method: str,
        path: str,
        body: dict | None = None,
        token: str | None = None,
        headers: dict[str, str] | None = None,
        raw_response: bool = False,
    ):
        hdrs = {"Content-Type": "application/json"}
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        if headers:
            hdrs.update(headers)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(cls.base_url + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as resp:
                raw = resp.read()
                if raw_response:
                    return resp.status, raw, dict(resp.headers)
                return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as he:
            raw = he.read()
            if raw_response:
                return he.code, raw, dict(he.headers)
            try:
                return he.code, json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                return he.code, {"raw": raw.decode("utf-8", errors="ignore")}

    def test_01_idor_and_rbac_access_control_matrix(self) -> None:
        # Admin creates secret task & discussion & timesheet on proj_b
        c_tb, tb = self.req("POST", "/api/tasks", {
            "title": "Beta Confidential Task", "project_id": self.proj_b, "assignee_id": self.pm_id, "estimated_hours": 16,
        }, token=self.admin_token)
        self.assertEqual(c_tb, 201)
        tb_id = tb["id"]

        # Also check delta response contract (#24): no bloated full workspace returned by default!
        self.assertNotIn("workspace", tb)
        self.assertIn("delta", tb)
        self.assertIn("task", tb)

        _, cmt_b = self.req("POST", f"/api/tasks/{tb_id}/comments", {"body": "Internal beta comment"}, token=self.admin_token)
        _, ts_b = self.req("POST", "/api/timesheets", {
            "project_id": self.proj_b, "task_id": tb_id, "member_id": self.pm_id,
            "work_date": date.today().isoformat(), "hours": 2.5, "status": "submitted",
        }, token=self.pm_token)

        # IDOR Matrix: dev_user & outsider_user CANNOT read details, edit, comment, checklist, or delete Beta task by ID
        for bad_tok in (self.dev_token, self.outsider_token, self.ro_token):
            self.assertEqual(self.req("GET", f"/api/tasks/{tb_id}/details", token=bad_tok)[0], 403)
            self.assertEqual(self.req("PATCH", f"/api/tasks/{tb_id}", {"title": "Hijacked"}, token=bad_tok)[0], 403)
            self.assertEqual(self.req("POST", f"/api/tasks/{tb_id}/comments", {"body": "XSS"}, token=bad_tok)[0], 403)
            self.assertEqual(self.req("DELETE", f"/api/tasks/{tb_id}", token=bad_tok)[0], 403)
            self.assertEqual(self.req("PATCH", f"/api/timesheets/{ts_b['id']}", {"status": "approved"}, token=bad_tok)[0], 403)

        # dev_user can work on proj_a, read_only CANNOT write even on proj_a
        c_ta, ta = self.req("POST", "/api/tasks", {
            "title": "Alpha Feature", "project_id": self.proj_a, "assignee_id": self.dev_id, "estimated_hours": 10,
        }, token=self.dev_token)
        self.assertEqual(c_ta, 201)
        self.assertEqual(self.req("POST", "/api/tasks", {"title": "RO Fail", "project_id": self.proj_a}, token=self.ro_token)[0], 403)
        self.assertEqual(self.req("PATCH", f"/api/tasks/{ta['id']}", {"status": "in_progress"}, token=self.ro_token)[0], 403)

        # Create isolated workspace & verify cross-tenant switch blocked for dev_user
        _, ws2 = self.req("POST", "/api/workspaces", {"name": "Isolated Tenant"}, token=self.admin_token)
        ws2_id = ws2["workspace"]["currentWorkspace"]["id"]
        self.assertEqual(self.req("POST", "/api/workspaces/switch", {"workspace_id": ws2_id}, token=self.dev_token)[0], 403)
        self.req("POST", "/api/workspaces/switch", {"workspace_id": "ws-initial"}, token=self.admin_token)
        ws_list = self.req("GET", "/api/workspace", token=self.admin_token)[1]["workspaces"]
        home_ws_id = [w["id"] for w in ws_list if w["name"] == "Acme Delivery"][0]
        self.req("POST", "/api/workspaces/switch", {"workspace_id": home_ws_id}, token=self.admin_token)

    def test_02_audit_log_immutability_exports_and_failures(self) -> None:
        # Trigger failed login -> logged in audit_log
        self.assertEqual(self.req("POST", "/api/auth/login", {"login_id": "dev.user", "password": "WrongPassword!"})[0], 401)
        # Trigger Estimate Ai chat -> logged in audit_log (returns 503 when GEMINI_API_KEY is unset, or 200 when set)
        ai_code, _ = self.req("POST", "/api/ai/chat", {"message": "Summarize risks"}, token=self.admin_token)
        self.assertIn(ai_code, (200, 503))
        # Trigger CSV audit export -> returns CSV and records export audit event
        c_exp, csv_raw, hdrs = self.req("GET", "/api/audit-logs/export", token=self.admin_token, raw_response=True)
        self.assertEqual(c_exp, 200)
        self.assertIn("text/csv", hdrs.get("Content-Type", ""))
        self.assertIn(b"UTC Timestamp", csv_raw)

        # Query audit log API (non-admin without audit.view denied)
        self.assertEqual(self.req("GET", "/api/audit-logs", token=self.dev_token)[0], 403)
        c_aud, aud = self.req("GET", "/api/audit-logs?limit=50", token=self.admin_token)
        self.assertEqual(c_aud, 200)
        actions = {row["event_type"] for row in aud["logs"]}
        self.assertIn("auth.setup", actions)
        self.assertIn("auth.login.failure", actions)
        self.assertIn("ai.chat", actions)
        self.assertTrue(all(row["created_at"].endswith("Z") for row in aud["logs"]))

        # Audit API rejects UPDATE / PATCH / DELETE with 405
        sample_id = aud["logs"][0]["id"]
        self.assertEqual(self.req("DELETE", f"/api/audit-logs/{sample_id}", token=self.admin_token)[0], 405)
        self.assertEqual(self.req("PATCH", f"/api/audit-logs/{sample_id}", {"summary": "tamper"}, token=self.admin_token)[0], 405)
        self.assertEqual(self.req("PUT", f"/api/audit-logs/{sample_id}", {"summary": "tamper"}, token=self.admin_token)[0], 405)

        # SQLite trigger also prevents direct DB UPDATE / DELETE on audit_log!
        import py_app.db as db_mod
        conn = sqlite3.connect(db_mod.DB_PATH)
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("UPDATE audit_log SET summary = 'tampered' WHERE id = ?", (sample_id,))
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM audit_log WHERE id = ?", (sample_id,))
        conn.close()

    def test_03_task_lifecycle_no_silent_overwrite_and_diffs(self) -> None:
        _, t_res = self.req("POST", "/api/tasks", {
            "title": "Lifecycle Task", "project_id": self.proj_a, "assignee_id": self.dev_id,
            "status": "planned", "progress": 60, "estimated_hours": 10,
        }, token=self.pm_token)
        tid = t_res["id"]

        # Move to in_progress -> progress MUST remain 60 (NOT overwritten silently to 35!) (#20)
        c1, r1 = self.req("PATCH", f"/api/tasks/{tid}", {"status": "in_progress"}, token=self.dev_token)
        self.assertEqual(c1, 200)
        self.assertEqual(r1["task"]["progress"], 60)

        # Move to in_review -> progress MUST remain 60 (NOT overwritten silently to 85!) (#20)
        c2, r2 = self.req("PATCH", f"/api/tasks/{tid}", {"status": "in_review"}, token=self.dev_token)
        self.assertEqual(c2, 200)
        self.assertEqual(r2["task"]["progress"], 60)

        # team_member cannot reassign or reschedule another owner's task without explicit permissions (#20)
        _, mat_res = self.req("GET", "/api/admin/permissions", token=self.admin_token)
        mat = mat_res["matrix"]
        mat["team_member"]["task.reassign"] = False
        mat["team_member"]["task.reschedule"] = False
        self.req("PUT", "/api/admin/permissions", {"matrix": mat}, token=self.admin_token)
        self.assertEqual(self.req("PATCH", f"/api/tasks/{tid}", {"assignee_id": self.pm_id}, token=self.dev_token)[0], 403)
        _, pm_t = self.req("POST", "/api/tasks", {
            "title": "PM Owned Task", "project_id": self.proj_a, "assignee_id": self.pm_id, "estimated_hours": 8,
        }, token=self.pm_token)
        self.assertEqual(self.req("PATCH", f"/api/tasks/{pm_t['id']}", {"due_date": (date.today() + timedelta(days=5)).isoformat()}, token=self.dev_token)[0], 403)

        # PM can complete with explicit progress=100 and audit log records before/after progress & status diffs
        c_done, r_done = self.req("PATCH", f"/api/tasks/{tid}", {"status": "completed", "progress": 100}, token=self.pm_token)
        self.assertEqual(c_done, 200)
        self.assertEqual(r_done["task"]["progress"], 100)
        _, aud = self.req("GET", "/api/audit-logs?event_type=task.update&limit=10", token=self.admin_token)
        matching = [a for a in aud["logs"] if a["target_id"] == tid and '"progress"' in (a["before_json"] or "")]
        self.assertTrue(matching)

    def test_04_timesheet_rules_period_locks_and_project_archive(self) -> None:
        today_s = date.today().isoformat()
        # 1. Draft does NOT increment task logged_hours (#19)
        _, t_res = self.req("POST", "/api/tasks", {
            "title": "Billing Task", "project_id": self.proj_a, "assignee_id": self.dev_id, "estimated_hours": 20,
        }, token=self.pm_token)
        tid = t_res["id"]

        c_d, ts_d = self.req("POST", "/api/timesheets", {
            "project_id": self.proj_a, "task_id": tid, "member_id": self.dev_id,
            "work_date": today_s, "hours": 4.0, "status": "draft", "notes": "Draft work",
        }, token=self.dev_token)
        self.assertEqual(c_d, 201)
        self.assertEqual(self.req("PATCH", f"/api/timesheets/{ts_d['id']}", {"hours": None}, token=self.dev_token)[0], 400)
        self.assertEqual(self.req("GET", f"/api/tasks/{tid}/details", token=self.dev_token)[1]["task"]["logged_hours"], 0.0)

        # 2. Duplicate prevention (409) (#19)
        self.assertEqual(self.req("POST", "/api/timesheets", {
            "project_id": self.proj_a, "task_id": tid, "member_id": self.dev_id,
            "work_date": today_s, "hours": 4.0, "status": "draft", "notes": "Draft work",
        }, token=self.dev_token)[0], 409)

        # 3. Daily hour cap (> 12h/day rejected) (#19)
        self.assertEqual(self.req("POST", "/api/timesheets", {
            "project_id": self.proj_a, "task_id": tid, "member_id": self.dev_id,
            "work_date": today_s, "hours": 9.0, "status": "submitted", "notes": "Over cap",
        }, token=self.dev_token)[0], 400)

        # 4. Submit draft -> now logged_hours == 4.0; designated project Approver approves/returns
        self.req("PATCH", f"/api/timesheets/{ts_d['id']}", {"status": "submitted"}, token=self.dev_token)
        self.assertEqual(self.req("GET", f"/api/tasks/{tid}/details", token=self.dev_token)[1]["task"]["logged_hours"], 4.0)
        self.assertEqual(self.req("PATCH", f"/api/timesheets/{ts_d['id']}", {"status": "approved"}, token=self.approver_token)[0], 200)

        # 5. Period Lock blocks new/edit/delete inside locked range (#14)
        lock_day = (date.today() - timedelta(days=10)).isoformat()
        c_lk, lk = self.req("POST", "/api/timesheets/locks", {
            "period_start": lock_day, "period_end": lock_day, "reason": "Closed cycle",
        }, token=self.admin_token)
        self.assertEqual(c_lk, 201)
        self.assertEqual(self.req("POST", "/api/timesheets", {
            "project_id": self.proj_a, "task_id": tid, "member_id": self.dev_id,
            "work_date": lock_day, "hours": 2.0, "status": "submitted",
        }, token=self.dev_token)[0], 409)
        self.req("DELETE", f"/api/timesheets/locks/{lk['id']}", token=self.admin_token)

        # 6. Archive Project preserves timesheets & restores cleanly (#14)
        self.assertEqual(self.req("DELETE", f"/api/projects/{self.proj_a}", token=self.admin_token)[0], 200)
        import py_app.db as db_mod
        conn = sqlite3.connect(db_mod.DB_PATH)
        kept = conn.execute("SELECT COUNT(*) FROM timesheets WHERE project_id = ?", (self.proj_a,)).fetchone()[0]
        conn.close()
        self.assertGreaterEqual(kept, 1)
        self.assertEqual(self.req("POST", f"/api/projects/{self.proj_a}/restore", {}, token=self.admin_token)[0], 200)

    def test_05_pagination_retention_and_user_deactivation(self) -> None:
        # Pagination on tasks (#24)
        _, pg = self.req("GET", "/api/tasks?limit=1&offset=0", token=self.admin_token)
        self.assertEqual(len(pg["tasks"]), 1)
        self.assertEqual(pg["limit"], 1)
        self.assertEqual(pg["offset"], 0)
        self.assertTrue(pg["has_more"])
        self.assertGreaterEqual(pg["total"], 2)

        # Retention policy save + run
        c_ret, ret = self.req("PUT", "/api/admin/retention", {"audit_days": 365, "archive_days": 90}, token=self.admin_token)
        self.assertEqual(c_ret, 200)
        self.assertEqual(ret["policy"]["archive_days"], 90)
        self.assertEqual(self.req("POST", "/api/admin/retention/apply", {}, token=self.admin_token)[0], 200)

        # User deactivation revokes session & prevents login (#18)
        self.assertEqual(self.req("PATCH", f"/api/admin/users/{self.ro_id}/status", {"is_active": False}, token=self.admin_token)[0], 200)
        self.assertEqual(self.req("GET", "/api/workspace", token=self.ro_token)[0], 401)
        self.assertEqual(self.req("POST", "/api/auth/login", {"login_id": "ro.user", "password": "Password123!"})[0], 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
