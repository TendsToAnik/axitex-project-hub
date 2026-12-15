"""End-to-end integration tests for Axitex Project Hub features F1-F10."""

from __future__ import annotations

import base64
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import urlencode

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

# Configure isolated temp DB and upload directory before importing app modules
TMP_DIR = tempfile.mkdtemp(prefix="axitex_test_")
os.environ["AXITEX_DB_PATH"] = os.path.join(TMP_DIR, "test_axitex.db")
os.environ["AXITEX_UPLOAD_DIR"] = os.path.join(TMP_DIR, "uploads")
os.environ["AXITEX_SEED_DEMO"] = "1"

from app import AxitexPythonServer, ensure_discussion_eod_column  # noqa: E402
from py_app.attachments import EICAR_SIGNATURE  # noqa: E402
from py_app.db import get_conn, init_db  # noqa: E402
from py_app.eod import run_eod_daily_jobs  # noqa: E402
from py_app.notifications import build_task_reply_address  # noqa: E402


class TestAxitexEnterprise(unittest.TestCase):
    server: ThreadingHTTPServer
    thread: threading.Thread
    base_url: str
    admin_token: str
    anik_token: str
    vidushi_token: str
    subham_token: str

    @classmethod
    def setUpClass(cls) -> None:
        init_db()
        ensure_discussion_eod_column()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AxitexPythonServer)
        port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        # First-time setup (creates admin + team passwords)
        code, setup_res = cls.req("POST", "/api/auth/setup", {
            "admin_password": "AdminPassword123!",
            "team_password": "TeamPassword123!",
        })
        assert code == 201, f"Setup failed: {setup_res}"
        cls.admin_token = setup_res["token"]

        _, anik_login = cls.req("POST", "/api/auth/login", {"login_id": "anik.mandal", "password": "TeamPassword123!"})
        cls.anik_token = anik_login["token"]

        _, vidushi_login = cls.req("POST", "/api/auth/login", {"login_id": "vidushi.sharma", "password": "TeamPassword123!"})
        cls.vidushi_token = vidushi_login["token"]

        _, subham_login = cls.req("POST", "/api/auth/login", {"login_id": "subham.kumar", "password": "TeamPassword123!"})
        cls.subham_token = subham_login["token"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        shutil.rmtree(TMP_DIR, ignore_errors=True)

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
                return he.code, json.loads(raw.decode("utf-8"))
            except Exception:
                return he.code, {"error": raw.decode("utf-8", errors="replace")}

    def test_00_public_info_pages_and_support_form(self) -> None:
        pages = {
            "/help": "Help Center",
            "/privacy": "Privacy Policy",
            "/support": "Support",
            "/legal": "Legal",
        }
        for path, heading in pages.items():
            code, body, _ = self.req("GET", path, raw_response=True)
            self.assertEqual(code, 200, path)
            html = body.decode("utf-8")
            self.assertIn(f"<h1>{heading}</h1>", html)
            self.assertIn('aria-label="Footer"', html)

        request = urllib.request.Request(
            self.base_url + "/support",
            data=urlencode(
                {
                    "name": "Test User",
                    "email": "test@example.com",
                    "login_id": "test.user",
                    "topic": "Other",
                    "message": "Please help with a test request.",
                    "website": "",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("Thanks, your request has been sent.".encode(), response.read())

        conn = get_conn()
        try:
            saved = conn.execute(
                "SELECT email FROM support_requests WHERE email = ?",
                ("test@example.com",),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(saved)

    def test_01_f1_subtasks_checklists_and_rollup(self) -> None:
        # Disable checklist automation temporarily so we test pure rollup math first
        self.req("PATCH", "/api/automations/auto-01", {"enabled": False}, token=self.admin_token)
        try:
            code, parent = self.req("POST", "/api/tasks", {
                "title": "F1 Parent Deliverable",
                "project_id": "p-portal",
                "estimated_hours": 20,
                "status": "in_progress",
            }, token=self.admin_token)
            self.assertEqual(code, 201)
            pid = parent["id"]

            # Add 2 subtasks: 10h @ 100% and 10h @ 0% => 50% rollup
            c1, _ = self.req("POST", f"/api/tasks/{pid}/subtasks", {
                "title": "Subtask A", "estimated_hours": 10, "status": "completed", "progress": 100
            }, token=self.admin_token)
            self.assertEqual(c1, 201)
            c2, _ = self.req("POST", f"/api/tasks/{pid}/subtasks", {
                "title": "Subtask B", "estimated_hours": 10, "status": "planned", "progress": 0
            }, token=self.admin_token)
            self.assertEqual(c2, 201)

            _, det = self.req("GET", f"/api/tasks/{pid}/details", token=self.admin_token)
            self.assertEqual(det["task"]["progress"], 50)
            self.assertEqual(len(det["subtasks"]), 2)

            # Add 1 checklist item (weight 5 => total weight 25, earned 10 -> 40%)
            soon_due = (date.today() + timedelta(days=2)).isoformat()
            c3, chk1 = self.req("POST", f"/api/tasks/{pid}/checklist", {
                "title": "Verify schema", "assignee_id": "m-anik", "due_date": soon_due, "effort_weight": 5
            }, token=self.admin_token)
            self.assertEqual(c3, 201)
            self.assertEqual(chk1["details"]["task"]["progress"], 40)

            # Tick checklist item done -> earned 15/25 = 60%
            c4, chk_upd = self.req("PATCH", f"/api/checklist/{chk1['id']}", {"is_done": True}, token=self.admin_token)
            self.assertEqual(c4, 200)
            self.assertEqual(chk_upd["details"]["task"]["progress"], 60)
        finally:
            self.req("PATCH", "/api/automations/auto-01", {"enabled": True}, token=self.admin_token)

    def test_02_f2_comments_mentions_and_edit_delete_rules(self) -> None:
        # Anik has access to p-portal, Vidushi has access to p-portal, Subham does NOT
        code, res = self.req("POST", "/api/tasks/t-206/comments", {
            "body": "Reviewing with @vidushi.sharma — @subham.kumar should not be notified"
        }, token=self.anik_token)
        self.assertEqual(code, 201)
        self.assertIn("m-vidushi", res["mentions"])
        self.assertNotIn("m-subham", res["mentions"])
        self.assertIn("subham.kumar", res["ignored_mentions"])
        cid = res["id"]

        # Verify Vidushi received mention notification
        _, v_notifs = self.req("GET", "/api/notifications", token=self.vidushi_token)
        self.assertTrue(any(n["event_type"] == "mentioned" and n["link_id"] == "t-206" for n in v_notifs["notifications"]))

        # Edit rule: Vidushi cannot edit Anik's comment
        code_forb, _ = self.req("PATCH", f"/api/comments/{cid}", {"body": "Hacked"}, token=self.vidushi_token)
        self.assertEqual(code_forb, 403)

        # Author Anik CAN edit
        code_ok, edited = self.req("PATCH", f"/api/comments/{cid}", {"body": "Updated by author @vidushi.sharma"}, token=self.anik_token)
        self.assertEqual(code_ok, 200)
        self.assertTrue(any(c["id"] == cid and c["edited_at"] for c in edited["details"]["comments"]))

        # Subham (outside project) cannot delete
        code_sub_del, _ = self.req("DELETE", f"/api/comments/{cid}", token=self.subham_token)
        self.assertEqual(code_sub_del, 403)

        # Author Anik CAN delete
        code_del, _ = self.req("DELETE", f"/api/comments/{cid}", token=self.anik_token)
        self.assertEqual(code_del, 200)

    def test_03_f3_attachments_limits_virus_scan_and_access(self) -> None:
        # 1. Valid upload to p-portal by Anik
        payload = base64.b64encode(b"Axitex design spec v1").decode("ascii")
        code, res = self.req("POST", "/api/attachments", {
            "task_id": "t-206",
            "filename": "spec.txt",
            "mime_type": "text/plain",
            "content_base64": payload,
        }, token=self.anik_token)
        self.assertEqual(code, 201)
        att_id = res["attachment"]["id"]
        self.assertEqual(res["attachment"]["scan_status"], "clean")

        # Project-level files have no task/comment link and are listed separately from task attachments.
        shared_code, shared_res = self.req("POST", "/api/attachments", {
            "project_id": "p-portal",
            "filename": "shared-guide.txt",
            "mime_type": "text/plain",
            "content_base64": payload,
        }, token=self.anik_token)
        self.assertEqual(shared_code, 201)
        shared_id = shared_res["attachment"]["id"]
        files_code, files_res = self.req("GET", "/api/projects/p-portal/files", token=self.anik_token)
        self.assertEqual(files_code, 200)
        self.assertEqual([item["id"] for item in files_res["files"]], [shared_id])
        files_deny, _ = self.req("GET", "/api/projects/p-portal/files", token=self.subham_token)
        self.assertEqual(files_deny, 403)

        boundary = "axitex-test-boundary"
        multipart_body = (
            f"--{boundary}\r\n".encode("ascii")
            + b'Content-Disposition: form-data; name="task_id"\r\n\r\n'
            + b"t-206\r\n"
            + f"--{boundary}\r\n".encode("ascii")
            + b'Content-Disposition: form-data; name="file"; filename="multipart.txt"\r\n'
            + b"Content-Type: text/plain\r\n\r\n"
            + b"Multipart upload content\r\n"
            + f"--{boundary}--\r\n".encode("ascii")
        )
        multipart_request = urllib.request.Request(
            self.base_url + "/api/attachments",
            data=multipart_body,
            headers={
                "Authorization": f"Bearer {self.anik_token}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
            method="POST",
        )
        with urllib.request.urlopen(multipart_request, timeout=10) as response:
            multipart_res = json.loads(response.read().decode("utf-8"))
            self.assertEqual(response.status, 201)
        self.assertEqual(multipart_res["attachment"]["original_name"], "multipart.txt")

        # 2. Download allowed for Vidushi (assigned to p-portal), forbidden for Subham (not on p-portal)
        dl_ok, dl_bytes, dl_hdrs = self.req("GET", f"/api/attachments/{att_id}/download", token=self.vidushi_token, raw_response=True)
        self.assertEqual(dl_ok, 200)
        self.assertEqual(dl_bytes, b"Axitex design spec v1")
        self.assertEqual(dl_hdrs.get("X-Content-Type-Options"), "nosniff")

        dl_deny, _, _ = self.req("GET", f"/api/attachments/{att_id}/download", token=self.subham_token, raw_response=True)
        self.assertEqual(dl_deny, 403)

        # 3. Blocked executable extension
        code_exe, _ = self.req("POST", "/api/attachments", {
            "task_id": "t-206",
            "filename": "payload.exe",
            "content_base64": payload,
        }, token=self.anik_token)
        self.assertEqual(code_exe, 400)

        # 4. EICAR virus test signature blocked with 422
        eicar_b64 = base64.b64encode(EICAR_SIGNATURE).decode("ascii")
        code_vir, vir_res = self.req("POST", "/api/attachments", {
            "task_id": "t-206",
            "filename": "eicar.txt",
            "content_base64": eicar_b64,
        }, token=self.anik_token)
        self.assertEqual(code_vir, 422)
        self.assertIn("virus scan", vir_res["error"].lower())

    def test_04_f8_notifications_preferences_retries_optout_push(self) -> None:
        # Check /sw.js exists
        sw_code, sw_bytes, _ = self.req("GET", "/sw.js", raw_response=True)
        self.assertEqual(sw_code, 200)
        self.assertIn(b"showNotification", sw_bytes)

        # Subscribe to Web Push
        sub_code, _ = self.req("POST", "/api/notifications/push-subscribe", {
            "endpoint": "browser://local/m-anik"
        }, token=self.anik_token)
        self.assertEqual(sub_code, 201)

        # Trigger simulated email failure -> enters retry queue (attempts=1, status=retrying)
        t_code, t_res = self.req("POST", "/api/notifications/test-push", {"simulate_email_fail": True}, token=self.anik_token)
        self.assertEqual(t_code, 201)
        deliveries = t_res["deliveries"]
        self.assertTrue(any(d["channel"] == "email" and d["status"] == "retrying" and d["attempts"] == 1 for d in deliveries))

        # Due-soon sweep on tomorrow catches tasks/checklist items due in next 48h
        swp_code, swp_res = self.req("POST", "/api/notifications/due-soon-sweep", {"reference_date": (date.today() + timedelta(days=1)).isoformat()}, token=self.admin_token)
        self.assertEqual(swp_code, 200)
        self.assertGreaterEqual(swp_res["created_count"], 1)

        # Opt-out via token
        _, prefs_res = self.req("GET", "/api/notifications/preferences", token=self.subham_token)
        opt_token = prefs_res["preferences"][0]["opt_out_token"]
        opt_code, opt_res = self.req("GET", f"/api/notifications/opt-out?token={opt_token}")
        self.assertEqual(opt_code, 200)
        self.assertTrue(opt_res["unsubscribed_all"])

    def test_05_f7_granular_roles_per_project_roles_and_matrix(self) -> None:
        # Assign Anik global role read_only, with per-project override on p-portal as team_member (and default on p-growth)
        c0, _ = self.req("PUT", "/api/admin/users/m-anik/projects", {
            "project_ids": ["p-portal", "p-growth"],
            "project_roles": {"p-portal": "team_member"}
        }, token=self.admin_token)
        self.assertEqual(c0, 200)
        c1, _ = self.req("PUT", "/api/admin/users/m-anik/role", {"role_id": "read_only"}, token=self.admin_token)
        self.assertEqual(c1, 200)

        try:
            # On p-growth (inherits workspace read_only), Anik cannot create task
            c_deny, _ = self.req("POST", "/api/tasks", {
                "title": "Blocked Read-only Task", "project_id": "p-growth"
            }, token=self.anik_token)
            self.assertEqual(c_deny, 403)

            # On p-portal (per-project override team_member), Anik CAN create task
            c_allow, _ = self.req("POST", "/api/tasks", {
                "title": "Allowed via Project Role", "project_id": "p-portal"
            }, token=self.anik_token)
            self.assertEqual(c_allow, 201)

            # Editable permission matrix: grant read_only task.comment temporarily and verify
            _, perm_cur = self.req("GET", "/api/admin/permissions", token=self.admin_token)
            mat = perm_cur["matrix"]
            mat["read_only"]["task.comment"] = True
            c_mat, _ = self.req("PUT", "/api/admin/permissions", {"matrix": mat}, token=self.admin_token)
            self.assertEqual(c_mat, 200)
            mat["read_only"]["task.comment"] = False
            self.req("PUT", "/api/admin/permissions", {"matrix": mat}, token=self.admin_token)
        finally:
            # Restore Anik back to team_member
            self.req("PUT", "/api/admin/users/m-anik/role", {"role_id": "team_member"}, token=self.admin_token)

        # Vidushi is Finance Approver -> can approve & return timesheets
        c_ts_ret, ts_res = self.req("PATCH", "/api/timesheets/ts-08", {
            "status": "returned", "reviewer_note": "Split UAT hours by module"
        }, token=self.vidushi_token)
        self.assertEqual(c_ts_ret, 200)
        self.assertEqual(ts_res["timesheet"]["id"], "ts-08")
        self.assertEqual(ts_res["timesheet"]["status"], "returned")

    def test_06_f9_mail_inbound_task_reply_and_reports(self) -> None:
        # 1. Email project address -> creates task
        c1, r1 = self.req("POST", "/api/mail/inbound", {
            "from_email": "saurav.soti@axitex.io",
            "to_email": "proj+ax-201@axitex.local",
            "subject": "Investigate Dataverse throttling",
            "body_text": "Please check API limits in staging.",
        }, token=self.admin_token)
        self.assertEqual(c1, 201)
        self.assertEqual(r1["action"], "task_created")
        created_tid = r1["task_id"]

        # 2. Reply to notification email -> creates comment on that task (stripping quoted reply)
        from py_app.db import get_conn
        conn = get_conn()
        reply_addr = build_task_reply_address(conn, "ws-axitex", created_tid)
        conn.close()

        c2, r2 = self.req("POST", "/api/mail/inbound", {
            "from_email": "vidushi.sharma@axitex.io",
            "to_email": reply_addr,
            "subject": f"Re: [Task:{created_tid}] Investigate Dataverse throttling",
            "body_text": "Checked with @saurav.soti — looks good.\nOn Mon wrote:\n> Original message",
        }, token=self.admin_token)
        self.assertEqual(c2, 201)
        self.assertEqual(r2["action"], "comment_created")

        # 3. Email status report
        c3, r3 = self.req("POST", "/api/mail/reports", {
            "recipients": ["abhrajyoti.sarkar@axitex.io"],
            "project_id": "p-power",
        }, token=self.vidushi_token)
        self.assertEqual(c3, 200)
        self.assertEqual(len(r3["report"]["recipients"]), 1)
        self.assertTrue(r3["report"]["recipients"][0]["sent"])

    def test_07_f5_custom_fields_and_workflows(self) -> None:
        # Add dropdown custom field on p-erp
        c1, _ = self.req("POST", "/api/projects/p-erp/custom-fields", {
            "name": "Deployment Tier", "field_type": "dropdown", "options": ["Staging", "Prod"]
        }, token=self.admin_token)
        self.assertEqual(c1, 201)

        # Configure workflow: planned -> in_progress -> in_review -> completed; in_review requires deployment_tier
        c2, _ = self.req("PUT", "/api/projects/p-erp/workflow", {
            "statuses": [
                {"key": "backlog", "label": "Backlog"},
                {"key": "planned", "label": "Planned"},
                {"key": "in_progress", "label": "In Progress"},
                {"key": "in_review", "label": "QA Review"},
                {"key": "completed", "label": "Done"},
            ],
            "transitions": {
                "planned": ["in_progress"],
                "in_progress": ["in_review"],
                "in_review": ["completed", "in_progress"],
            },
            "required_fields": {
                "in_review": ["deployment_tier"]
            },
        }, token=self.admin_token)
        self.assertEqual(c2, 200)

        # Create task in planned
        c3, t_res = self.req("POST", "/api/tasks", {
            "title": "F5 Workflow Task", "project_id": "p-erp", "status": "planned"
        }, token=self.admin_token)
        self.assertEqual(c3, 201)
        tid = t_res["id"]

        # Disallowed transition planned -> completed must fail 400
        c_bad, _ = self.req("PATCH", f"/api/tasks/{tid}", {"status": "completed"}, token=self.admin_token)
        self.assertEqual(c_bad, 400)

        # Move planned -> in_progress succeeds
        c_ok1, _ = self.req("PATCH", f"/api/tasks/{tid}", {"status": "in_progress"}, token=self.admin_token)
        self.assertEqual(c_ok1, 200)

        # Move in_progress -> in_review without required deployment_tier fails 400
        c_req_fail, req_err = self.req("PATCH", f"/api/tasks/{tid}", {"status": "in_review"}, token=self.admin_token)
        self.assertEqual(c_req_fail, 400)
        self.assertIn("Deployment Tier", req_err["error"])

        # With deployment_tier="Prod" -> succeeds!
        c_ok2, _ = self.req("PATCH", f"/api/tasks/{tid}", {
            "status": "in_review", "custom_values": {"deployment_tier": "Prod"}
        }, token=self.admin_token)
        self.assertEqual(c_ok2, 200)

    def test_08_f4_automations_triggers_and_scheduled_sweep(self) -> None:
        # Create task on p-growth with a checklist item
        c1, t_res = self.req("POST", "/api/tasks", {
            "title": "F4 Checklist Automation Task", "project_id": "p-growth", "status": "in_progress"
        }, token=self.admin_token)
        self.assertEqual(c1, 201)
        tid = t_res["id"]

        _, chk_res = self.req("POST", f"/api/tasks/{tid}/checklist", {"title": "Final signoff"}, token=self.admin_token)
        cid = chk_res["id"]

        # Tick checklist done -> auto-01 moves to in_review -> auto-02 assigns m-abhrajyoti as reviewer!
        c2, upd = self.req("PATCH", f"/api/checklist/{cid}", {"is_done": True}, token=self.admin_token)
        self.assertEqual(c2, 200)
        self.assertEqual(upd["details"]["task"]["status"], "in_review")
        self.assertEqual(upd["details"]["task"]["reviewer_id"], "m-abhrajyoti")

        # Run scheduled sweep (overdue + recurring)
        c3, swp = self.req("POST", "/api/automations/run-scheduled", {"reference_date": (date.today() + timedelta(days=10)).isoformat()}, token=self.admin_token)
        self.assertEqual(c3, 200)
        self.assertGreaterEqual(swp["count"], 1)

    def test_09_f6_integrations_git_google_tokens_and_webhooks(self) -> None:
        # 1. Slack mock webhook + test
        c1, _ = self.req("PUT", "/api/integrations/slack", {
            "name": "Slack", "enabled": True, "config": {"webhook_url": "mock://slack"}
        }, token=self.admin_token)
        self.assertEqual(c1, 200)
        c_t, t_res = self.req("POST", "/api/integrations/slack/test", {}, token=self.admin_token)
        self.assertEqual(c_t, 200)
        self.assertTrue(any(r["provider"] == "slack" and r["status_code"] == 200 for r in t_res["results"]))

        # 2. GitHub webhook auto-links commit to t-204
        c_git, g_res = self.req("POST", "/api/webhooks/git/github", {
            "repository": {"full_name": "axitex/hub"},
            "commits": [{"id": "abc123456789", "message": "fix: polish tokens for t-204", "url": "https://github.com/axitex/hub/commit/abc123", "author": {"name": "Anik"}}],
        })
        self.assertEqual(c_git, 200)
        self.assertEqual(g_res["linked_count"], 1)

        # 3. Google Calendar .ics export
        ics_code, ics_bytes, _ = self.req("GET", "/api/tasks/t-204/calendar.ics", token=self.admin_token, raw_response=True)
        self.assertEqual(ics_code, 200)
        self.assertIn(b"BEGIN:VCALENDAR", ics_bytes)

        # 4. Public API Token + Outbound Webhook
        c_tok, tok_res = self.req("POST", "/api/tokens", {"name": "CI Token", "scopes": ["read", "write"]}, token=self.admin_token)
        self.assertEqual(c_tok, 201)
        raw_api_key = tok_res["raw_token"]
        self.assertTrue(raw_api_key.startswith("axk_"))

        c_wh, _ = self.req("POST", "/api/webhooks", {"name": "Mock Hook", "url": "mock://webhook"}, token=self.admin_token)
        self.assertEqual(c_wh, 201)

        # Use public /api/v1/* with X-API-Key
        v1_code, v1_projs = self.req("GET", "/api/v1/projects", headers={"X-API-Key": raw_api_key})
        self.assertEqual(v1_code, 200)
        self.assertGreaterEqual(len(v1_projs["projects"]), 4)

    def test_10_f10_multi_tenant_workspace_isolation(self) -> None:
        # Subham does NOT belong to ws-crestline -> switching must return 403
        c_forb, _ = self.req("POST", "/api/workspaces/switch", {"workspace_id": "ws-crestline"}, token=self.subham_token)
        self.assertEqual(c_forb, 403)

        # Anik belongs to both ws-axitex and ws-crestline -> switch succeeds & isolates projects/tasks
        c_sw, ws2 = self.req("POST", "/api/workspaces/switch", {"workspace_id": "ws-crestline"}, token=self.anik_token)
        self.assertEqual(c_sw, 200)
        self.assertEqual(ws2["workspace"]["currentWorkspace"]["id"], "ws-crestline")
        ws2_pids = {p["id"] for p in ws2["workspace"]["projects"]}
        self.assertEqual(ws2_pids, {"p-cl-portal"})
        ws2_tids = {t["id"] for t in ws2["workspace"]["tasks"]}
        self.assertIn("t-cl-01", ws2_tids)
        self.assertNotIn("t-206", ws2_tids)

        # Create a brand new workspace as admin and verify clean empty isolation
        c_new, ws3 = self.req("POST", "/api/workspaces", {"name": "Client Zeta Space", "client_name": "Zeta"}, token=self.admin_token)
        self.assertEqual(c_new, 201)
        self.assertEqual(len(ws3["workspace"]["projects"]), 0)
        self.assertEqual(len(ws3["workspace"]["tasks"]), 0)

        # Switch back to ws-axitex
        self.req("POST", "/api/workspaces/switch", {"workspace_id": "ws-axitex"}, token=self.admin_token)
        self.req("POST", "/api/workspaces/switch", {"workspace_id": "ws-axitex"}, token=self.anik_token)

    def test_12_sms_password_recovery_and_admin_alert(self) -> None:
        provider_env = {
            "TWILIO_ACCOUNT_SID": "AC" + "1" * 32,
            "TWILIO_AUTH_TOKEN": "test-auth-token",
            "TWILIO_VERIFY_SERVICE_SID": "VA" + "2" * 32,
        }
        phone = "+14155552671"
        with patch.dict(os.environ, provider_env), \
             patch("app.send_twilio_verification") as send_code, \
             patch("app.check_twilio_verification", return_value=True) as check_code:
            c_send, send_res = self.req(
                "POST", "/api/profile/recovery-phone/send", {"phone": phone}, token=self.anik_token
            )
            self.assertEqual(c_send, 200, send_res)
            send_code.assert_called_once_with(phone)

            c_verify, verify_res = self.req(
                "POST",
                "/api/profile/recovery-phone/verify",
                {"phone": phone, "code": "123456"},
                token=self.anik_token,
            )
            self.assertEqual(c_verify, 200, verify_res)
            self.assertEqual(verify_res["phone_masked"], "•••• 2671")

            c_known, known_res = self.req("POST", "/api/auth/password-reset/request", {"phone": phone})
            c_unknown, unknown_res = self.req(
                "POST", "/api/auth/password-reset/request", {"phone": "+14155552672"}
            )
            self.assertEqual(c_known, 200)
            self.assertEqual(c_unknown, 200)
            self.assertEqual(known_res["message"], unknown_res["message"])
            self.assertEqual(send_code.call_count, 2)

            check_code.return_value = False
            c_bad_code, _ = self.req(
                "POST",
                "/api/auth/password-reset/verify",
                {"phone": phone, "code": "000000", "new_password": "NewTeamPassword123!"},
            )
            self.assertEqual(c_bad_code, 400)

            check_code.return_value = True
            c_reset, reset_res = self.req(
                "POST",
                "/api/auth/password-reset/verify",
                {"phone": phone, "code": "123456", "new_password": "NewTeamPassword123!"},
            )
            self.assertEqual(c_reset, 200, reset_res)
            c_login, _ = self.req(
                "POST",
                "/api/auth/login",
                {"login_id": "anik.mandal", "password": "NewTeamPassword123!"},
            )
            self.assertEqual(c_login, 200)
            check_code.assert_any_call(phone, "000000")
            check_code.assert_any_call(phone, "123456")

        conn = get_conn()
        try:
            alert = conn.execute(
                "SELECT body FROM notifications WHERE event_type = 'security.alert' AND body LIKE ?",
                ("%Anik Mandal reset their account password%",),
            ).fetchone()
            self.assertIsNotNone(alert)
            remaining_sessions = conn.execute(
                "SELECT COUNT(*) FROM sessions s JOIN team_members tm ON tm.id = s.member_id WHERE tm.login_id = 'anik.mandal'"
            ).fetchone()[0]
            self.assertEqual(remaining_sessions, 1)
        finally:
            conn.close()

    def test_11_project_eod_updates_feed_reminders_and_export(self) -> None:
        today = date.today().isoformat()
        chat_code, chat_res = self.req(
            "POST",
            "/api/discussions",
            {
                "project_id": "p-portal",
                "message": "EOD chat update",
                "eod_date": today,
            },
            token=self.anik_token,
        )
        self.assertEqual(chat_code, 201, chat_res)
        self.assertEqual(chat_res["discussion"]["eod_date"], today)

        chat_feed_code, chat_feed = self.req(
            "GET",
            f"/api/discussions?project_id=p-portal&kind=eod&eod_date={today}",
            token=self.anik_token,
        )
        self.assertEqual(chat_feed_code, 200)
        self.assertEqual([entry["id"] for entry in chat_feed["discussions"]], [chat_res["discussion"]["id"]])

        invalid_chat_code, _ = self.req(
            "POST",
            "/api/discussions",
            {"project_id": "p-portal", "message": "Invalid date", "eod_date": "2026-02-31"},
            token=self.anik_token,
        )
        self.assertEqual(invalid_chat_code, 400)
        future_chat_code, future_chat_res = self.req(
            "POST",
            "/api/discussions",
            {
                "project_id": "p-portal",
                "message": "Future update",
                "eod_date": (date.today() + timedelta(days=1)).isoformat(),
            },
            token=self.anik_token,
        )
        self.assertEqual(future_chat_code, 400)
        self.assertEqual(future_chat_res["error"], "EOD updates cannot be dated in the future.")

        conn = get_conn()
        try:
            expected_hours = conn.execute(
                """
                SELECT COALESCE(SUM(hours), 0) FROM timesheets
                WHERE workspace_id = 'ws-axitex' AND project_id = 'p-portal'
                  AND member_id = 'm-anik' AND work_date = ?
                """,
                (today,),
            ).fetchone()[0]
        finally:
            conn.close()
        post_code, post_res = self.req(
            "POST",
            "/api/projects/p-portal/eod",
            {
                "date": today,
                "done_today": "Finished the project portal review",
                "blockers": "Waiting on API access",
                "plan_tomorrow": "Complete regression checks",
                "linked_task_ids": ["t-206"],
            },
            token=self.anik_token,
        )
        self.assertEqual(post_code, 200, post_res)
        first_id = post_res["update"]["id"]
        self.assertEqual(post_res["update"]["timesheet_hours"], round(expected_hours, 1))

        feed_code, feed = self.req("GET", f"/api/projects/p-portal/eod?date={today}", token=self.vidushi_token)
        self.assertEqual(feed_code, 200)
        self.assertEqual(feed["entries"][0]["author_name"], "Anik Mandal")
        self.assertEqual(feed["entries"][0]["linked_tasks"][0]["id"], "t-206")
        self.assertFalse(feed["can_manage"])

        search_code, search_feed = self.req(
            "GET", f"/api/projects/p-portal/eod?date={today}&q=waiting+on+api", token=self.vidushi_token
        )
        self.assertEqual(search_code, 200)
        self.assertEqual(len(search_feed["entries"]), 1)

        update_code, update_res = self.req(
            "POST",
            "/api/projects/p-portal/eod",
            {
                "date": today,
                "done_today": "Finished the portal review and regression checks",
                "blockers": "",
                "plan_tomorrow": "Prepare the release notes",
                "linked_task_ids": ["t-206"],
            },
            token=self.anik_token,
        )
        self.assertEqual(update_code, 200)
        self.assertEqual(update_res["update"]["id"], first_id)

        old_date = (date.today() - timedelta(days=1)).isoformat()
        past_code, past_res = self.req(
            "POST",
            "/api/projects/p-portal/eod",
            {
                "date": old_date,
                "done_today": "Late change",
                "plan_tomorrow": "No change",
                "linked_task_ids": [],
            },
            token=self.anik_token,
        )
        self.assertEqual(past_code, 200, past_res)
        past_feed_code, past_feed = self.req(
            "GET", f"/api/projects/p-portal/eod?date={old_date}", token=self.anik_token
        )
        self.assertEqual(past_feed_code, 200)
        self.assertTrue(past_feed["can_submit"])
        self.assertEqual(past_feed["current_user_entry"]["done_today"], "Late change")

        future_date = (date.today() + timedelta(days=1)).isoformat()
        future_code, _ = self.req(
            "POST",
            "/api/projects/p-portal/eod",
            {
                "date": future_date,
                "done_today": "Future update",
                "plan_tomorrow": "No change",
                "linked_task_ids": [],
            },
            token=self.anik_token,
        )
        self.assertEqual(future_code, 400)

        denied_code, _ = self.req("GET", f"/api/projects/p-portal/eod?date={today}", token=self.subham_token)
        self.assertEqual(denied_code, 403)

        export_code, export_bytes, export_headers = self.req(
            "GET", f"/api/projects/p-portal/eod-export?date={today}", token=self.anik_token, raw_response=True
        )
        self.assertEqual(export_code, 200)
        self.assertIn(b"Finished the portal review", export_bytes)
        self.assertIn("text/csv", export_headers.get("Content-Type", ""))

        manager_code, manager_feed = self.req(
            "GET", f"/api/projects/p-portal/eod?date={today}", token=self.admin_token
        )
        self.assertEqual(manager_code, 200)
        self.assertTrue(manager_feed["can_manage"])
        missing_members = [member for member in manager_feed["members"] if not member["submitted"]]
        self.assertTrue(missing_members)

        conn = get_conn()
        try:
            stats = run_eod_daily_jobs(conn, "ws-axitex", today)
            conn.commit()
            reminder = conn.execute(
                """
                SELECT 1 FROM notifications
                WHERE workspace_id = 'ws-axitex' AND project_id = 'p-portal'
                  AND member_id = ? AND event_type = 'eod_reminder'
                """,
                (missing_members[0]["id"],),
            ).fetchone()
            self.assertIsNotNone(reminder)
            lead = conn.execute("SELECT tm.email FROM projects p JOIN team_members tm ON tm.id = p.lead_id WHERE p.id = 'p-portal'").fetchone()
            summary_mail = conn.execute(
                "SELECT 1 FROM email_outbox WHERE workspace_id = 'ws-axitex' AND to_email = ? AND subject LIKE ?",
                (lead["email"], "%EOD summary%"),
            ).fetchone()
            self.assertIsNotNone(summary_mail)

            repeated = run_eod_daily_jobs(conn, "ws-axitex", today)
            conn.commit()
            self.assertEqual(repeated["reminders_sent"], 0)
            self.assertEqual(repeated["emails_sent"], 0)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
