#!/usr/bin/env python3
"""
Axitex Project Hub — Pure Python 3 Web Server Entry Point
Serves the entire application directly on port 3000 (or behind Node proxy on 5055):
  - GET /                -> Dynamically rendered from py_app/views.py
  - GET /sw.js           -> Service Worker for Web Push notifications
  - GET /assets/<path>   -> Confined static asset serving from public/assets/
  - /api/* & /api/v1/*   -> Multi-workspace RBAC REST API, SQLite, Audit Log, Automations, Mail & Estimate Ai
"""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import secrets
import sqlite3
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from email.parser import BytesParser
from email.policy import default as email_default_policy
from email.utils import collapse_rfc2231_value
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from axitex_ai import ask_axitex_ai, get_ai_status
from py_app.attachments import (
    MAX_ATTACHMENT_BYTES,
    decode_attachment_payload,
    delete_attachment_record,
    get_upload_root,
    resolve_attachment_disk_path,
    save_attachment_file,
)
from py_app.backups import start_backup_scheduler
from py_app.audit import (
    apply_retention_policy,
    export_audit_csv,
    get_retention_policy,
    query_audit_logs,
    record_audit,
    upsert_retention_policy,
)
from py_app.auth import (
    TwilioVerifyError,
    allow_otp_attempt,
    check_twilio_verification,
    create_session,
    get_env_admin_password,
    get_primary_admin_login,
    hash_password,
    is_twilio_verify_configured,
    is_demo_seed_enabled,
    is_workspace_initialized,
    normalize_recovery_phone,
    revoke_session,
    send_twilio_verification,
    verify_login,
)
from py_app.automations import fire_automations_for_event, run_scheduled_automations
from py_app.db import (
    authenticate_headers,
    compute_delta_payload,
    compute_workspace_payload,
    enrich_task_dict,
    get_accessible_project_ids,
    get_assigned_projects_map,
    get_conn,
    init_db,
    log_activity,
    public_member,
    recompute_task_logged_hours,
    recompute_task_rollup,
    rows_to_dicts,
)
from py_app.eod import export_eod_csv, get_project_eod_feed, run_eod_daily_jobs, save_eod_update, start_eod_scheduler
from py_app.integrations import (
    build_google_calendar_url,
    build_task_ics,
    create_api_token,
    emit_webhook_event,
    link_git_item,
    list_api_tokens,
    list_integrations,
    process_git_webhook,
    send_chat_alerts,
    upsert_integration_config,
)
from py_app.info_pages import INFO_ROUTES, render_info_page, save_support_request
from py_app.mail_service import extract_mention_member_ids, process_inbound_email, send_project_report_email
from py_app.notifications import (
    SERVICE_WORKER_JS,
    _send_smtp_or_outbox,
    dispatch_notification,
    opt_out_by_token,
    process_delivery_queue,
    run_due_soon_sweep,
    update_user_preferences,
)
from py_app.rbac import (
    ALL_PERMISSION_KEYS,
    PERMISSION_CATALOG,
    ROLES,
    VALID_ROLE_IDS,
    get_permission_matrix,
    has_permission,
    normalize_role_id,
    seed_role_permissions,
)
from py_app.views import render_app_document
from py_app.work_timer import get_work_timers, start_timer_scheduler
from py_app.workflows import (
    VALID_CUSTOM_FIELD_TYPES,
    get_project_custom_fields,
    get_project_workflow,
    slugify_key,
    upsert_project_workflow,
    validate_custom_values,
    validate_workflow_transition_and_requirements,
)

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_ASSETS_DIR = os.path.realpath(os.path.join(ROOT_DIR, "public", "assets"))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_iso() -> str:
    return date.today().isoformat()


def _resolve_bind() -> tuple[str, int]:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "3000"))
    args = sys.argv[1:]
    for i, arg in enumerate(args):
        if arg == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
        elif arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
        elif arg == "--host" and i + 1 < len(args):
            host = args[i + 1]
        elif arg.startswith("--host="):
            host = arg.split("=", 1)[1]
    return host, port


HOST, PORT = _resolve_bind()


def load_dotenv() -> None:
    env_path = os.path.join(ROOT_DIR, ".env")
    if not os.path.isfile(env_path):
        return
    try:
        with open(env_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key:
                    os.environ.setdefault(key, val)
    except Exception:
        pass


def _validate_iso_date(val) -> str | None:
    s = str(val or "").strip()
    if len(s) != 10:
        return None
    try:
        date.fromisoformat(s)
        return s
    except ValueError:
        return None


def ensure_discussion_eod_column() -> None:
    conn = get_conn()
    try:
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(discussions)").fetchall()
        }
        if "eod_date" not in columns:
            conn.execute("ALTER TABLE discussions ADD COLUMN eod_date TEXT")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_discussions_project_eod
            ON discussions(workspace_id, project_id, eod_date)
            """
        )
        conn.commit()
    finally:
        conn.close()


def _normalize_work_days(raw) -> str | None:
    if raw is None:
        return "1,2,3,4,5"
    items = raw if isinstance(raw, list) else str(raw).split(",")
    nums = sorted({int(str(x).strip()) for x in items if str(x).strip().isdigit() and 1 <= int(str(x).strip()) <= 7})
    if not nums:
        return None
    return ",".join(str(n) for n in nums)


VALID_CURRENCIES = {"USD", "INR", "EUR", "GBP", "AUD", "CAD", "SGD"}


class AxitexPythonServer(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _client_ip(self) -> str:
        fwd = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        if fwd:
            return fwd
        return self.client_address[0] if self.client_address else ""

    def _user_agent(self) -> str:
        return str(self.headers.get("User-Agent") or "")[:160]

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        data: bytes,
        cache_control: str = "no-store",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, payload: dict | list) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", raw)

    def _read_raw_body(self, max_bytes: int = 16 * 1024 * 1024) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return b""
        if length > max_bytes:
            raise ValueError(f"Request payload exceeds {max_bytes // (1024 * 1024)} MB limit.")
        return self.rfile.read(length)

    def _read_json(self) -> dict[str, Any]:
        raw = self._read_raw_body(16 * 1024 * 1024)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _read_multipart(self) -> tuple[dict[str, str], list[dict]]:
        ctype = self.headers.get("Content-Type", "")
        raw = self._read_raw_body(MAX_ATTACHMENT_BYTES + 1024 * 1024)
        msg = BytesParser(policy=email_default_policy).parsebytes(
            f"Content-Type: {ctype}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + raw
        )
        fields: dict[str, str] = {}
        files: list[dict] = []
        if msg.is_multipart():
            for part in msg.iter_parts():
                name = part.get_param("name", header="Content-Disposition")
                if isinstance(name, tuple):
                    name = collapse_rfc2231_value(name)
                filename = part.get_filename()
                payload = part.get_payload(decode=True)
                if payload is None:
                    payload_bytes = b""
                elif isinstance(payload, bytes):
                    payload_bytes = payload
                elif isinstance(payload, str):
                    payload_bytes = payload.encode("utf-8")
                else:
                    raise ValueError("Multipart part payload must be text or bytes.")
                if filename:
                    files.append(
                        {
                            "field": name or "file",
                            "filename": filename,
                            "mime_type": part.get_content_type() or "application/octet-stream",
                            "data": payload_bytes,
                        }
                    )
                elif name:
                    fields[name] = payload_bytes.decode("utf-8", errors="replace")
        return fields, files

    def _serve_asset(self, url_path: str) -> None:
        rel = unquote(url_path[len("/assets/"):]).lstrip("/")
        candidate = os.path.realpath(os.path.join(PUBLIC_ASSETS_DIR, rel))
        if not candidate.startswith(PUBLIC_ASSETS_DIR + os.sep) or not os.path.isfile(candidate):
            self._send_bytes(404, "text/plain; charset=utf-8", b"Asset not found")
            return
        ctype, _ = mimetypes.guess_type(candidate)
        with open(candidate, "rb") as fh:
            data = fh.read()
        self._send_bytes(200, ctype or "application/octet-stream", data, cache_control="public, max-age=3600")

    def _require_token_scope(self, user: dict, scope: str) -> bool:
        if user.get("auth_type") != "api_token":
            return True
        scopes = user.get("api_token_scopes") or []
        return scope in scopes or "admin" in scopes or "*" in scopes

    def _can_approve_project_timesheets(self, conn, user: dict, ws_id: str, project_id: str) -> bool:
        if has_permission(conn, user, "timesheet.approve", ws_id, project_id):
            return True
        proj = conn.execute("SELECT approver_id FROM projects WHERE id = ? AND workspace_id = ?", (project_id, ws_id)).fetchone()
        return bool(proj and proj["approver_id"] == user["id"])

    def _check_period_locked(self, conn, ws_id: str, work_date: str) -> str | None:
        row = conn.execute(
            "SELECT * FROM timesheet_period_locks WHERE workspace_id = ? AND period_start <= ? AND period_end >= ? LIMIT 1",
            (ws_id, work_date, work_date),
        ).fetchone()
        if row:
            return f"Timesheet period {row['period_start']} to {row['period_end']} is locked ({row['reason'] or 'Closed period'})."
        return None

    def _get_daily_ts_cap(self, conn, ws_id: str) -> float:
        ws = conn.execute("SELECT settings_json FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
        if ws:
            try:
                cfg = json.loads(ws["settings_json"] or "{}")
                cap = float(cfg.get("daily_timesheet_cap_hours", 12.0))
                if 1.0 <= cap <= 24.0:
                    return cap
            except Exception:
                pass
        return 12.0

    def _build_task_details(self, conn, ws_id: str, task_row) -> dict:
        task = enrich_task_dict(conn, task_row)
        subtasks = [
            enrich_task_dict(conn, r)
            for r in conn.execute(
                "SELECT * FROM tasks WHERE workspace_id = ? AND parent_task_id = ? AND archived_at IS NULL ORDER BY position ASC, due_date ASC",
                (ws_id, task["id"]),
            ).fetchall()
        ]
        checklist = rows_to_dicts(
            conn.execute(
                "SELECT * FROM task_checklist_items WHERE workspace_id = ? AND task_id = ? ORDER BY position ASC, created_at ASC",
                (ws_id, task["id"]),
            ).fetchall()
        )
        comments = rows_to_dicts(
            conn.execute(
                "SELECT * FROM task_comments WHERE workspace_id = ? AND task_id = ? AND deleted_at IS NULL ORDER BY created_at ASC",
                (ws_id, task["id"]),
            ).fetchall()
        )
        for c in comments:
            try:
                c["mentions"] = json.loads(c.get("mentions_json") or "[]")
            except Exception:
                c["mentions"] = []
        attachments = rows_to_dicts(
            conn.execute(
                "SELECT id, workspace_id, project_id, task_id, comment_id, uploader_id, original_name, mime_type, size_bytes, sha256, scan_status, scan_detail, created_at FROM attachments WHERE workspace_id = ? AND task_id = ? ORDER BY created_at DESC",
                (ws_id, task["id"]),
            ).fetchall()
        )
        git_links = rows_to_dicts(
            conn.execute(
                "SELECT * FROM task_git_links WHERE workspace_id = ? AND task_id = ? ORDER BY created_at DESC",
                (ws_id, task["id"]),
            ).fetchall()
        )
        external_links = rows_to_dicts(
            conn.execute(
                "SELECT * FROM task_external_links WHERE workspace_id = ? AND task_id = ? ORDER BY created_at DESC",
                (ws_id, task["id"]),
            ).fetchall()
        )
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (task["project_id"],)).fetchone()
        proj_dict = dict(proj) if proj else None
        return {
            "task": task,
            "subtasks": subtasks,
            "checklist": checklist,
            "comments": comments,
            "attachments": attachments,
            "git_links": git_links,
            "external_links": external_links,
            "custom_fields": get_project_custom_fields(conn, task["project_id"]),
            "workflow": get_project_workflow(conn, task["project_id"], ws_id),
            "google_calendar_url": build_google_calendar_url(task, proj_dict),
            "ics_download_url": f"/api/tasks/{task['id']}/calendar.ics",
        }

    def _write_resp(self, conn, user: dict, ws_id: str, base_payload: dict, project_id: str | None = None, include_ws: bool = False) -> dict:
        out = dict(base_payload)
        out["delta"] = compute_delta_payload(conn, user, ws_id, project_id=project_id)
        if include_ws:
            out["workspace"] = compute_workspace_payload(conn, user, ws_id)
        return out

    def _handle_get_identity_and_admin_routes(
        self,
        conn: sqlite3.Connection,
        path: str,
        qs: dict[str, list[str]],
        user: dict[str, Any],
        ws_id: str,
    ) -> bool:
        if path == "/api/auth/me":
            self._send_json(200, {"user": user})
            return True

        if path == "/api/workspace":
            ref_d = _validate_iso_date(qs.get("ref_date", [""])[0])
            ref_obj = date.fromisoformat(ref_d) if ref_d else None
            self._send_json(200, compute_workspace_payload(conn, user, ws_id, reference_date=ref_obj))
            return True

        if path == "/api/workspaces":
            rows = rows_to_dicts(
                conn.execute(
                    """
                    SELECT w.*, wm.role_id, wm.is_default
                    FROM workspace_members wm
                    JOIN workspaces w ON w.id = wm.workspace_id
                    WHERE wm.member_id = ?
                    ORDER BY wm.is_default DESC, w.created_at ASC
                    """,
                    (user["id"],),
                ).fetchall()
            )
            self._send_json(200, {"workspaces": rows, "active_workspace_id": ws_id})
            return True

        if path == "/api/admin/permissions":
            if not has_permission(conn, user, "admin.manage_roles", ws_id):
                self._send_json(403, {"error": "Permission 'admin.manage_roles' required."})
                return True
            self._send_json(
                200,
                {
                    "roles": ROLES,
                    "permissions": PERMISSION_CATALOG,
                    "matrix": get_permission_matrix(conn, ws_id),
                },
            )
            return True

        if path == "/api/audit-logs":
            if not has_permission(conn, user, "audit.view", ws_id):
                self._send_json(403, {"error": "Permission 'audit.view' required."})
                return True
            res = query_audit_logs(
                conn,
                ws_id,
                event_type=(qs.get("event_type", [""])[0] or "").strip(),
                actor_id=(qs.get("actor_id", [""])[0] or "").strip(),
                target_type=(qs.get("target_type", [""])[0] or "").strip(),
                date_from=(qs.get("date_from", [""])[0] or "").strip(),
                date_to=(qs.get("date_to", [""])[0] or "").strip(),
                limit=int(qs.get("limit", ["50"])[0] or 50),
                offset=int(qs.get("offset", ["0"])[0] or 0),
            )
            self._send_json(200, res)
            return True

        if path == "/api/audit-logs/export":
            if not has_permission(conn, user, "audit.view", ws_id):
                self._send_json(403, {"error": "Permission 'audit.view' required."})
                return True
            csv_text = export_audit_csv(conn, ws_id, user, ip_address=self._client_ip())
            conn.commit()
            self._send_bytes(
                200,
                "text/csv; charset=utf-8",
                csv_text.encode("utf-8"),
                extra_headers={"Content-Disposition": 'attachment; filename="axitex-audit-log.csv"'},
            )
            return True
        return False

    def _handle_get_report_routes(
        self,
        conn: sqlite3.Connection,
        path: str,
        qs: dict[str, list[str]],
        user: dict[str, Any],
        ws_id: str,
        accessible_pids: set[str],
        can_view_all: bool,
    ) -> bool:
        if path == "/api/admin/retention":
            if not has_permission(conn, user, "workspace.manage", ws_id):
                self._send_json(403, {"error": "Permission 'workspace.manage' required."})
                return True
            self._send_json(200, {"policy": get_retention_policy(conn, ws_id)})
            return True

        if path == "/api/timesheets/locks":
            rows = rows_to_dicts(
                conn.execute("SELECT * FROM timesheet_period_locks WHERE workspace_id = ? ORDER BY period_start DESC", (ws_id,)).fetchall()
            )
            self._send_json(200, {"locks": rows})
            return True

        if path == "/api/timesheets/export":
            rows = rows_to_dicts(
                conn.execute("SELECT * FROM timesheets WHERE workspace_id = ? ORDER BY work_date DESC", (ws_id,)).fetchall()
            )
            can_app_all = has_permission(conn, user, "timesheet.approve", ws_id)
            visible_ts = [
                r for r in rows
                if (can_app_all and (can_view_all or r["project_id"] in accessible_pids))
                or (r["member_id"] == user["id"] and r["project_id"] in accessible_pids)
            ]
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["ID", "Work Date", "Member ID", "Project ID", "Task ID", "Hours", "Billable", "Status", "Notes"])
            for r in visible_ts:
                w.writerow([r["id"], r["work_date"], r["member_id"], r["project_id"], r["task_id"] or "", r["hours"], "Yes" if r["billable"] else "No", r["status"], r["notes"]])
            record_audit(conn, ws_id, user, "export.timesheets_csv", "exported timesheets CSV", "timesheets", ws_id, after_obj={"count": len(visible_ts)}, ip_address=self._client_ip(), user_agent=self._user_agent())
            conn.commit()
            self._send_bytes(
                200,
                "text/csv; charset=utf-8",
                buf.getvalue().encode("utf-8"),
                extra_headers={"Content-Disposition": 'attachment; filename="axitex-timesheets.csv"'},
            )
            return True

        if path == "/api/timesheets":
            lim = max(1, min(200, int(qs.get("limit", ["50"])[0] or 50)))
            off = max(0, int(qs.get("offset", ["0"])[0] or 0))
            raw_proj = (qs.get("project_id", ["all"])[0] or "all").strip()
            raw_st = (qs.get("status", ["all"])[0] or "all").strip().lower()
            clauses = ["workspace_id = ?"]
            params: list[object] = [ws_id]
            if not can_view_all:
                if not accessible_pids:
                    self._send_json(200, {"timesheets": [], "total": 0, "limit": lim, "offset": off, "has_more": False})
                    return True
                pids = sorted(accessible_pids)
                clauses.append(f"project_id IN ({','.join('?' for _ in pids)})")
                params.extend(pids)
            if not has_permission(conn, user, "timesheet.approve", ws_id):
                clauses.append("member_id = ?")
                params.append(user["id"])
            if raw_proj != "all":
                clauses.append("project_id = ?")
                params.append(raw_proj)
            if raw_st != "all":
                clauses.append("status = ?")
                params.append(raw_st)
            where_sql = " WHERE " + " AND ".join(clauses)
            total = conn.execute(f"SELECT COUNT(*) FROM timesheets{where_sql}", tuple(params)).fetchone()[0]
            rows = rows_to_dicts(conn.execute(f"SELECT * FROM timesheets{where_sql} ORDER BY work_date DESC, created_at DESC LIMIT ? OFFSET ?", tuple(params) + (lim, off)).fetchall())
            self._send_json(200, {"timesheets": rows, "total": total, "limit": lim, "offset": off, "has_more": (off + len(rows)) < total})
            return True

        if path == "/api/discussions":
            lim = max(1, min(200, int(qs.get("limit", ["50"])[0] or 50)))
            off = max(0, int(qs.get("offset", ["0"])[0] or 0))
            raw_proj = (qs.get("project_id", ["all"])[0] or "all").strip()
            clauses = ["workspace_id = ?"]
            params = [ws_id]
            if not can_view_all:
                if not accessible_pids:
                    self._send_json(200, {"discussions": [], "total": 0, "limit": lim, "offset": off, "has_more": False})
                    return True
                pids = sorted(accessible_pids)
                clauses.append(f"project_id IN ({','.join('?' for _ in pids)})")
                params.extend(pids)
            if raw_proj != "all":
                clauses.append("project_id = ?")
                params.append(raw_proj)
            if (qs.get("kind", [""])[0] or "").strip().lower() == "eod":
                clauses.append("eod_date IS NOT NULL")
            raw_eod_date = (qs.get("eod_date", [""])[0] or "").strip()
            if raw_eod_date:
                eod_date = _validate_iso_date(raw_eod_date)
                if not eod_date:
                    self._send_json(400, {"error": "A valid EOD date is required."})
                    return True
                clauses.append("eod_date = ?")
                params.append(eod_date)
            where_sql = " WHERE " + " AND ".join(clauses)
            total = conn.execute(f"SELECT COUNT(*) FROM discussions{where_sql}", tuple(params)).fetchone()[0]
            rows = rows_to_dicts(conn.execute(f"SELECT * FROM discussions{where_sql} ORDER BY created_at DESC LIMIT ? OFFSET ?", tuple(params) + (lim, off)).fetchall())
            self._send_json(200, {"discussions": rows, "total": total, "limit": lim, "offset": off, "has_more": (off + len(rows)) < total})
            return True
        return False

    def _handle_get_collection_routes(
        self,
        conn: sqlite3.Connection,
        path: str,
        qs: dict[str, list[str]],
        ws_id: str,
        accessible_pids: set[str],
        can_view_all: bool,
    ) -> bool:
        if path in ("/api/tasks", "/api/v1/tasks"):
            raw_project_id = (qs.get("project_id", ["all"])[0] or "all").strip()
            raw_priority = (qs.get("priority", ["all"])[0] or "all").strip().lower()
            raw_status = (qs.get("status", ["all"])[0] or "all").strip().lower()
            raw_q = (qs.get("q", [""])[0] or "").strip().lower()
            lim = max(1, min(500, int(qs.get("limit", ["100"])[0] or 100)))
            off = max(0, int(qs.get("offset", ["0"])[0] or 0))

            assignee_ids: list[str] = []
            for chunk in qs.get("assignee_ids", []):
                for item in chunk.split(","):
                    cleaned = item.strip()
                    if cleaned and cleaned != "all" and cleaned not in assignee_ids:
                        assignee_ids.append(cleaned)

            filters_meta = {"project_id": raw_project_id, "priority": raw_priority, "status": raw_status, "assignee_ids": assignee_ids, "q": raw_q}
            if raw_project_id != "all" and not can_view_all and raw_project_id not in accessible_pids:
                self._send_json(200, {"tasks": [], "total": 0, "limit": lim, "offset": off, "has_more": False, "filters": filters_meta})
                return True

            clauses = ["workspace_id = ?", "archived_at IS NULL"]
            params = [ws_id]

            if not can_view_all:
                if not accessible_pids:
                    self._send_json(200, {"tasks": [], "total": 0, "limit": lim, "offset": off, "has_more": False, "filters": filters_meta})
                    return True
                pid_list = sorted(accessible_pids)
                clauses.append(f"project_id IN ({','.join('?' for _ in pid_list)})")
                params.extend(pid_list)

            if raw_project_id and raw_project_id != "all":
                clauses.append("project_id = ?")
                params.append(raw_project_id)
            if raw_priority in ("critical", "high", "medium", "low"):
                clauses.append("priority = ?")
                params.append(raw_priority)
            if raw_status and raw_status != "all":
                clauses.append("status = ?")
                params.append(raw_status)
            if assignee_ids:
                clauses.append(f"assignee_id IN ({','.join('?' for _ in assignee_ids)})")
                params.extend(assignee_ids)
            if raw_q:
                like_pat = f"%{raw_q}%"
                clauses.append("(LOWER(title) LIKE ? OR LOWER(description) LIKE ? OR LOWER(tags) LIKE ?)")
                params.extend([like_pat, like_pat, like_pat])

            where_sql = f" WHERE {' AND '.join(clauses)}"
            total = conn.execute(f"SELECT COUNT(*) FROM tasks{where_sql}", tuple(params)).fetchone()[0]
            sql = f"SELECT * FROM tasks{where_sql} ORDER BY status, position ASC, due_date ASC LIMIT ? OFFSET ?"
            rows = [enrich_task_dict(conn, r) for r in conn.execute(sql, tuple(params) + (lim, off)).fetchall()]
            self._send_json(
                200,
                {
                    "tasks": rows,
                    "total": total,
                    "limit": lim,
                    "offset": off,
                    "has_more": (off + len(rows)) < total,
                    "filters": filters_meta,
                },
            )
            return True

        if path == "/api/v1/projects":
            all_p = rows_to_dicts(conn.execute("SELECT * FROM projects WHERE workspace_id = ? AND archived_at IS NULL ORDER BY created_at", (ws_id,)).fetchall())
            projs = [p for p in all_p if can_view_all or p["id"] in accessible_pids]
            self._send_json(200, {"projects": projs, "workspace_id": ws_id})
            return True
        return False

    def _handle_get_task_resource_routes(
        self,
        conn: sqlite3.Connection,
        parts: list[str],
        user: dict[str, Any],
        ws_id: str,
        accessible_pids: set[str],
        can_view_all: bool,
    ) -> bool:
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "details":
            tid = parts[2]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not can_view_all and task["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "No access to this project's task."})
                return True
            self._send_json(200, self._build_task_details(conn, ws_id, task))
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "comments":
            tid = parts[2]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not can_view_all and task["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "No access to this project."})
                return True
            comments = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM task_comments WHERE workspace_id = ? AND task_id = ? AND deleted_at IS NULL ORDER BY created_at ASC",
                    (ws_id, tid),
                ).fetchall()
            )
            self._send_json(200, {"comments": comments})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "calendar.ics":
            tid = parts[2]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not can_view_all and task["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "No access to this project."})
                return True
            proj = conn.execute("SELECT * FROM projects WHERE id = ?", (task["project_id"],)).fetchone()
            ics = build_task_ics(dict(task), dict(proj) if proj else None)
            record_audit(conn, ws_id, user, "export.calendar_ics", "exported task calendar .ics", "task", tid, ip_address=self._client_ip())
            conn.commit()
            self._send_bytes(
                200,
                "text/calendar; charset=utf-8",
                ics.encode("utf-8"),
                extra_headers={"Content-Disposition": f'attachment; filename="{tid}.ics"'},
            )
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "attachments" and parts[3] == "download":
            aid = parts[2]
            att = conn.execute("SELECT * FROM attachments WHERE id = ? AND workspace_id = ?", (aid, ws_id)).fetchone()
            if not att:
                self._send_json(404, {"error": "Attachment not found."})
                return True
            if not can_view_all and att["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "You do not have project access to download this file."})
                return True
            if att["scan_status"] != "clean":
                self._send_json(403, {"error": "File is quarantined due to virus scan."})
                return True
            disk_path = resolve_attachment_disk_path(dict(att))
            if not disk_path or not os.path.isfile(disk_path):
                self._send_json(404, {"error": "Stored file missing on disk."})
                return True
            with open(disk_path, "rb") as fh:
                blob = fh.read()
            self._send_bytes(
                200,
                att["mime_type"] or "application/octet-stream",
                blob,
                extra_headers={
                    "Content-Disposition": f'attachment; filename="{att["original_name"]}"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
            return True
        return False

    def _handle_get_project_routes(
        self,
        conn: sqlite3.Connection,
        parts: list[str],
        qs: dict[str, list[str]],
        user: dict[str, Any],
        ws_id: str,
        accessible_pids: set[str],
        can_view_all: bool,
    ) -> bool:
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "config":
            pid = parts[2]
            if not can_view_all and pid not in accessible_pids:
                self._send_json(403, {"error": "No access to this project."})
                return True
            self._send_json(
                200,
                {
                    "project_id": pid,
                    "custom_fields": get_project_custom_fields(conn, pid),
                    "workflow": get_project_workflow(conn, pid, ws_id),
                },
            )
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "files":
            pid = parts[2]
            project = conn.execute(
                "SELECT 1 FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL",
                (pid, ws_id),
            ).fetchone()
            if not project:
                self._send_json(404, {"error": "Project not found."})
                return True
            if not can_view_all and pid not in accessible_pids:
                self._send_json(403, {"error": "No access to this project."})
                return True
            files = rows_to_dicts(
                conn.execute(
                    """
                    SELECT a.*, tm.name AS uploader_name
                    FROM attachments a
                    LEFT JOIN team_members tm ON tm.id = a.uploader_id
                    WHERE a.workspace_id = ? AND a.project_id = ?
                      AND a.task_id IS NULL AND a.comment_id IS NULL
                    ORDER BY a.created_at DESC
                    """,
                    (ws_id, pid),
                ).fetchall()
            )
            self._send_json(200, {"project_id": pid, "files": files})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] in ("eod", "eod-export"):
            pid = parts[2]
            project = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL",
                (pid, ws_id),
            ).fetchone()
            if not project:
                self._send_json(404, {"error": "Project not found."})
                return True
            is_project_lead = project["lead_id"] == user["id"]
            can_manage_eod = (
                is_project_lead
                or has_permission(conn, user, "project.manage_members", ws_id, pid)
            )
            if not can_view_all and pid not in accessible_pids and not can_manage_eod:
                self._send_json(403, {"error": "No access to this project."})
                return True
            update_date = _validate_iso_date(qs.get("date", [_today_iso()])[0])
            if not update_date or update_date > _today_iso():
                self._send_json(400, {"error": "A valid date up to today is required."})
                return True
            feed = get_project_eod_feed(
                conn,
                ws_id,
                pid,
                update_date,
                user["id"],
                can_manage_eod,
                member_id=(qs.get("member_id", ["all"])[0] or "all")[:100],
                search=(qs.get("q", [""])[0] or "")[:300],
            )
            feed["can_submit"] = can_view_all or can_manage_eod or bool(
                conn.execute(
                    """
                    SELECT 1
                    FROM team_members tm
                    JOIN workspace_members wm ON wm.member_id = tm.id AND wm.workspace_id = ?
                    LEFT JOIN project_members pm ON pm.project_id = ? AND pm.member_id = tm.id
                    WHERE tm.id = ? AND tm.is_active = 1
                      AND (pm.member_id IS NOT NULL OR ? = tm.id)
                    """,
                    (ws_id, pid, user["id"], project["lead_id"]),
                ).fetchone()
            )
            if parts[3] == "eod-export":
                record_audit(
                    conn,
                    ws_id,
                    user,
                    "export.eod_csv",
                    f"exported EOD feed for {project['code']} on {update_date}",
                    "project",
                    pid,
                    after_obj={"date": update_date, "row_count": len(feed["entries"])},
                    ip_address=self._client_ip(),
                    user_agent=self._user_agent(),
                )
                conn.commit()
                safe_code = "".join(ch for ch in str(project["code"]) if ch.isalnum() or ch in "-_") or pid
                self._send_bytes(
                    200,
                    "text/csv; charset=utf-8",
                    export_eod_csv(feed),
                    extra_headers={
                        "Content-Disposition": f'attachment; filename="eod-{safe_code}-{update_date}.csv"',
                    },
                )
                return True
            feed["today"] = _today_iso()
            self._send_json(200, feed)
            return True
        return False

    def _handle_get_misc_routes(
        self,
        conn: sqlite3.Connection,
        path: str,
        qs: dict[str, list[str]],
        user: dict[str, Any],
        ws_id: str,
        accessible_pids: set[str],
    ) -> bool:
        if path == "/api/calendars/regions":
            rows = rows_to_dicts(conn.execute("SELECT * FROM regional_calendars WHERE workspace_id = ? ORDER BY region_code", (ws_id,)).fetchall())
            self._send_json(200, {"regions": rows})
            return True

        if path == "/api/calendars/holidays":
            rows = rows_to_dicts(conn.execute("SELECT * FROM holidays WHERE workspace_id = ? ORDER BY holiday_date", (ws_id,)).fetchall())
            self._send_json(200, {"holidays": rows})
            return True

        if path == "/api/calendars/leaves":
            rows = rows_to_dicts(conn.execute("SELECT * FROM member_leaves WHERE workspace_id = ? ORDER BY start_date DESC", (ws_id,)).fetchall())
            self._send_json(200, {"leaves": rows})
            return True

        if path == "/api/notifications":
            lim = max(1, min(100, int(qs.get("limit", ["40"])[0] or 40)))
            off = max(0, int(qs.get("offset", ["0"])[0] or 0))
            total = conn.execute("SELECT COUNT(*) FROM notifications WHERE workspace_id = ? AND member_id = ?", (ws_id, user["id"])).fetchone()[0]
            unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE workspace_id = ? AND member_id = ? AND is_read = 0", (ws_id, user["id"])).fetchone()[0]
            rows = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM notifications WHERE workspace_id = ? AND member_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (ws_id, user["id"], lim, off),
                ).fetchall()
            )
            self._send_json(200, {"notifications": rows, "unread": unread, "total": total, "limit": lim, "offset": off, "has_more": (off + len(rows)) < total})
            return True

        if path == "/api/notifications/preferences":
            from py_app.notifications import ensure_user_preferences

            prefs = ensure_user_preferences(conn, ws_id, user["id"])
            conn.commit()
            self._send_json(200, {"preferences": prefs})
            return True

        if path == "/api/automations":
            rows = rows_to_dicts(conn.execute("SELECT * FROM automation_rules WHERE workspace_id = ? ORDER BY created_at ASC", (ws_id,)).fetchall())
            self._send_json(200, {"automations": rows})
            return True

        if path == "/api/integrations":
            self._send_json(200, {"integrations": list_integrations(conn, ws_id)})
            return True

        if path == "/api/tokens":
            if not has_permission(conn, user, "integration.manage", ws_id):
                self._send_json(403, {"error": "Permission 'integration.manage' required."})
                return True
            self._send_json(200, {"tokens": list_api_tokens(conn, ws_id)})
            return True

        if path in ("/api/webhooks", "/api/v1/webhooks"):
            if not has_permission(conn, user, "integration.manage", ws_id):
                self._send_json(403, {"error": "Permission 'integration.manage' required."})
                return True
            whs = rows_to_dicts(
                conn.execute("SELECT id, workspace_id, name, url, events_json, enabled, created_by, created_at FROM webhooks WHERE workspace_id = ? ORDER BY created_at DESC", (ws_id,)).fetchall()
            )
            self._send_json(200, {"webhooks": whs})
            return True

        if path == "/api/ai/status":
            status_info = get_ai_status()
            status_info["accessible_projects"] = len(accessible_pids)
            status_info["user"] = user["login_id"]
            self._send_json(200, status_info)
            return True
        return False

    def _handle_get_authenticated_routes(
        self,
        conn: sqlite3.Connection,
        path: str,
        parts: list[str],
        qs: dict[str, list[str]],
        user: dict[str, Any],
        ws_id: str,
        accessible_pids: set[str],
        can_view_all: bool,
    ) -> bool:
        if path in ("/api/work-timers", "/api/v1/work-timers"):
            project_id = (qs.get("project_id") or [None])[0]
            self._send_json(
                200,
                get_work_timers(conn, ws_id, user, can_view_all, accessible_pids, project_id),
            )
            return True
        if self._handle_get_identity_and_admin_routes(conn, path, qs, user, ws_id):
            return True
        if self._handle_get_report_routes(conn, path, qs, user, ws_id, accessible_pids, can_view_all):
            return True
        if self._handle_get_collection_routes(conn, path, qs, ws_id, accessible_pids, can_view_all):
            return True
        if self._handle_get_task_resource_routes(conn, parts, user, ws_id, accessible_pids, can_view_all):
            return True
        if self._handle_get_project_routes(conn, parts, qs, user, ws_id, accessible_pids, can_view_all):
            return True
        if self._handle_get_misc_routes(conn, path, qs, user, ws_id, accessible_pids):
            return True
        return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        parts = [p for p in path.split("/") if p]
        qs = parse_qs(parsed.query)

        if path in ("/", "/index", "/app", "/estimate-ai", "/axitex-ai", "/axitex_ai", "/capacity"):
            html_bytes = render_app_document().encode("utf-8")
            self._send_bytes(200, "text/html; charset=utf-8", html_bytes)
            return

        if path in INFO_ROUTES:
            html_bytes = render_info_page(path).encode("utf-8")
            self._send_bytes(200, "text/html; charset=utf-8", html_bytes)
            return

        if path == "/sw.js":
            self._send_bytes(200, "application/javascript; charset=utf-8", SERVICE_WORKER_JS.encode("utf-8"))
            return

        if path.startswith("/assets/"):
            self._serve_asset(path)
            return

        if path == "/favicon.ico":
            fav = os.path.realpath(os.path.join(ROOT_DIR, "public", "favicon.ico"))
            if os.path.isfile(fav):
                with open(fav, "rb") as fh:
                    self._send_bytes(200, "image/png", fh.read(), cache_control="public, max-age=3600")
            else:
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not found")
            return

        if path == "/api/health":
            self._send_json(200, {"status": "ok", "runtime": f"Pure Python {sys.version.split()[0]}"})
            return

        conn = get_conn()
        try:
            if path == "/api/auth/status":
                initialized = is_workspace_initialized(conn)
                demo_mode = is_demo_seed_enabled()
                admin_login = get_primary_admin_login(conn)
                accounts = []
                if demo_mode or initialized:
                    # Only expose demo login picker when demo mode is explicitly enabled
                    if demo_mode:
                        accounts = rows_to_dicts(
                            conn.execute(
                                "SELECT login_id, name, role, role_type, initials, avatar_bg FROM team_members WHERE is_active = 1 "
                                "ORDER BY CASE WHEN role_type = 'admin' THEN 0 ELSE 1 END, name"
                            ).fetchall()
                        )
                self._send_json(
                    200,
                    {
                        "initialized": initialized,
                        "demoMode": demo_mode,
                        "envAdminConfigured": bool(get_env_admin_password()),
                        "adminLoginId": admin_login,
                        "accounts": accounts,
                    },
                )
                return

            if path == "/api/notifications/opt-out":
                token = (qs.get("token", [""])[0] or "").strip()
                if not token:
                    self._send_json(400, {"error": "Opt-out token is required."})
                    return
                res = opt_out_by_token(conn, token)
                if not res:
                    self._send_json(404, {"error": "Invalid opt-out token."})
                    return
                conn.commit()
                self._send_json(200, {"ok": True, **res})
                return

            user = authenticate_headers(conn, self.headers)
            if not user:
                self._send_json(401, {"error": "Authentication required. Please sign in."})
                return

            ws_id = user["workspace_id"]
            if not self._require_token_scope(user, "read"):
                self._send_json(403, {"error": "API token lacks 'read' scope."})
                return

            accessible_pids = get_accessible_project_ids(conn, user, ws_id)
            can_view_all = has_permission(conn, user, "project.view_all", ws_id)

            if self._handle_get_authenticated_routes(
                conn, path, parts, qs, user, ws_id, accessible_pids, can_view_all
            ):
                return
            self._send_json(404, {"error": f"Unknown endpoint: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
        finally:
            conn.close()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        parts = [p for p in path.split("/") if p]
        qs = parse_qs(parsed.query)
        conn = get_conn()
        try:
            now_iso = _utc_now_iso()
            today_str = _today_iso()
            ip = self._client_ip()
            ua = self._user_agent()

            if path == "/support":
                content_type = self.headers.get("Content-Type", "").partition(";")[0].strip().lower()
                if content_type != "application/x-www-form-urlencoded":
                    self._send_bytes(415, "text/plain; charset=utf-8", b"Expected a URL-encoded support form.")
                    return
                try:
                    raw_form = self._read_raw_body(max_bytes=32 * 1024)
                except ValueError:
                    self._send_bytes(413, "text/plain; charset=utf-8", b"Support request is too large.")
                    return
                try:
                    fields = parse_qs(raw_form.decode("utf-8"), keep_blank_values=True, max_num_fields=8)
                except (UnicodeDecodeError, ValueError):
                    self._send_bytes(400, "text/plain; charset=utf-8", b"Invalid support form.")
                    return
                form = {
                    key: fields.get(key, [""])[0]
                    for key in ("name", "email", "login_id", "topic", "message", "website")
                }
                ok, message = save_support_request(conn, form)
                status = "ok" if ok else "error"
                page = render_info_page("/support", status=status, message=message, values=form)
                self._send_bytes(
                    200 if ok else 400,
                    "text/html; charset=utf-8",
                    page.encode("utf-8"),
                )
                return

            if path.startswith("/api/audit-logs"):
                self._send_json(405, {"error": "Audit log entries cannot be created or modified manually."})
                return

            # Multipart file upload (F3)
            ctype = self.headers.get("Content-Type", "")
            if path == "/api/attachments" and "multipart/form-data" in ctype.lower():
                user = authenticate_headers(conn, self.headers)
                if not user:
                    self._send_json(401, {"error": "Authentication required."})
                    return
                ws_id = user["workspace_id"]
                fields, files = self._read_multipart()
                task_id = (fields.get("task_id") or "").strip() or None
                comment_id = (fields.get("comment_id") or "").strip() or None
                project_id = (fields.get("project_id") or "").strip()
                if task_id and not project_id:
                    t = conn.execute("SELECT project_id FROM tasks WHERE id = ? AND workspace_id = ?", (task_id, ws_id)).fetchone()
                    if t:
                        project_id = t["project_id"]
                if not project_id:
                    self._send_json(400, {"error": "project_id or valid task_id is required."})
                    return
                accessible_pids = get_accessible_project_ids(conn, user, ws_id)
                if not has_permission(conn, user, "project.view_all", ws_id, project_id) and project_id not in accessible_pids:
                    self._send_json(403, {"error": "You do not have access to this project."})
                    return
                if not has_permission(conn, user, "attachment.upload", ws_id, project_id):
                    self._send_json(403, {"error": "Permission 'attachment.upload' denied."})
                    return
                if not files:
                    self._send_json(400, {"error": "No file uploaded."})
                    return
                fobj = files[0]
                att, err, code = save_attachment_file(
                    conn, ws_id, project_id, user["id"], fobj["filename"], fobj["mime_type"], fobj["data"], task_id=task_id, comment_id=comment_id
                )
                if err:
                    record_audit(conn, ws_id, user, "attachment.blocked", "attachment upload rejected", "attachment", fobj["filename"], status="blocked", detail=err, ip_address=ip)
                    conn.commit()
                    self._send_json(code, {"error": err})
                    return
                if att is None:
                    raise RuntimeError("Attachment storage returned no record without an error.")
                log_activity(conn, user["id"], "attached file", "attachment", att["original_name"], project_id, ws_id)
                record_audit(conn, ws_id, user, "attachment.upload", "uploaded file attachment", "attachment", att["id"], after_obj={"filename": att["original_name"], "size": att["size_bytes"]}, ip_address=ip)
                conn.commit()
                inc_ws = qs.get("include_workspace", ["0"])[0] == "1"
                self._send_json(201, self._write_resp(conn, user, ws_id, {"attachment": att}, project_id=project_id, include_ws=inc_ws))
                return

            body = self._read_json()
            inc_ws = bool(body.get("include_workspace")) or qs.get("include_workspace", ["0"])[0] == "1"

            if self._handle_post_setup(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua):
                return
            if self._handle_post_auth(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua):
                return
            user = authenticate_headers(conn, self.headers)
            if not user:
                self._send_json(401, {"error": "Authentication required."})
                return
            ws_id = user["workspace_id"]
            if not self._require_token_scope(user, "write"):
                self._send_json(403, {"error": "API token lacks 'write' scope."})
                return
            if self._handle_post_profile_auth(conn, path, body, user, ws_id, ip, ua):
                return
            accessible_pids = get_accessible_project_ids(conn, user, ws_id)
            can_view_all = has_permission(conn, user, "project.view_all", ws_id)

            if self._handle_post_workspaces(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_projects(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_eod(conn, path, parts, body, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_tasks_and_attachments(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_timesheets(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_calendars(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_notifications(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            if self._handle_post_automations(conn, path, parts, qs, body, inc_ws, now_iso, today_str, ip, ua, user, ws_id, accessible_pids, can_view_all):
                return
            self._send_json(404, {"error": f"Unknown endpoint: {path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
        finally:
            conn.close()

    def _handle_post_profile_auth(self, conn: sqlite3.Connection, path: str, body: dict[str, Any], user: dict[str, Any], ws_id: str, ip: str, ua: str) -> bool:
        if path == "/api/profile/recovery-phone/send":
            phone = normalize_recovery_phone(str(body.get("phone") or ""))
            if not phone:
                self._send_json(400, {"error": "Enter a valid phone number in international format, such as +14155552671."})
                return True
            if not is_twilio_verify_configured():
                self._send_json(503, {"error": "SMS verification is not configured. Contact your workspace administrator."})
                return True
            if not allow_otp_attempt("recovery-phone-send", phone, ip, 3):
                self._send_json(429, {"error": "Too many code requests. Wait 15 minutes before trying again."})
                return True
            existing = conn.execute(
                "SELECT id FROM team_members WHERE recovery_phone = ? AND id != ?",
                (phone, user["id"]),
            ).fetchone()
            if existing:
                self._send_json(409, {"error": "That phone number is already verified for another account."})
                return True
            try:
                send_twilio_verification(phone)
            except TwilioVerifyError:
                self._send_json(503, {"error": "Could not send a verification code. Check the phone number and try again."})
                return True
            conn.execute("UPDATE team_members SET pending_recovery_phone = ? WHERE id = ?", (phone, user["id"]))
            record_audit(conn, ws_id, user, "profile.recovery_phone.code_sent", "sent recovery phone verification code", "user", user["id"], ip_address=ip, user_agent=ua)
            conn.commit()
            self._send_json(200, {"ok": True, "message": "Verification code sent."})
            return True

        if path == "/api/profile/recovery-phone/verify":
            phone = normalize_recovery_phone(str(body.get("phone") or ""))
            code = str(body.get("code") or "").strip()
            if not phone or not code.isdigit() or not 4 <= len(code) <= 10:
                self._send_json(400, {"error": "Enter the phone number and valid verification code."})
                return True
            if not is_twilio_verify_configured():
                self._send_json(503, {"error": "SMS verification is not configured. Contact your workspace administrator."})
                return True
            if not allow_otp_attempt("recovery-phone-check", phone, ip, 5):
                self._send_json(429, {"error": "Too many verification attempts. Wait 15 minutes before trying again."})
                return True
            pending = conn.execute(
                "SELECT pending_recovery_phone FROM team_members WHERE id = ?",
                (user["id"],),
            ).fetchone()
            if not pending or pending["pending_recovery_phone"] != phone:
                self._send_json(400, {"error": "Request a new verification code for this phone number."})
                return True
            try:
                verified = check_twilio_verification(phone, code)
            except TwilioVerifyError:
                self._send_json(503, {"error": "Could not verify the code. Try again later."})
                return True
            if not verified:
                self._send_json(400, {"error": "The verification code is invalid or expired."})
                return True
            existing = conn.execute(
                "SELECT id FROM team_members WHERE recovery_phone = ? AND id != ?",
                (phone, user["id"]),
            ).fetchone()
            if existing:
                self._send_json(409, {"error": "That phone number is already verified for another account."})
                return True
            conn.execute(
                "UPDATE team_members SET recovery_phone = ?, pending_recovery_phone = '' WHERE id = ?",
                (phone, user["id"]),
            )
            record_audit(conn, ws_id, user, "profile.recovery_phone.verified", "verified recovery phone", "user", user["id"], ip_address=ip, user_agent=ua)
            conn.commit()
            self._send_json(200, {"ok": True, "phone_masked": f"•••• {phone[-4:]}"})
            return True
        return False

    def _handle_post_setup(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str) -> bool:
        # ---- First-Run Setup Wizard (#17) ----
        if path == "/api/auth/setup":
            if is_workspace_initialized(conn):
                self._send_json(403, {"error": "Workspace credentials are already configured."})
                return True
            admin_pw = str(body.get("admin_password") or "")
            team_pw = str(body.get("team_password") or "")
            if len(admin_pw) < 8:
                self._send_json(400, {"error": "Admin password must be at least 8 characters."})
                return True
            if team_pw and len(team_pw) < 8:
                self._send_json(400, {"error": "Initial employee password must be at least 8 characters."})
                return True

            existing_admin = conn.execute("SELECT * FROM team_members WHERE role_type = 'admin' LIMIT 1").fetchone()
            if existing_admin:
                conn.execute(
                    "UPDATE team_members SET password_hash = ? WHERE id = ?",
                    (hash_password(admin_pw), existing_admin["id"]),
                )
                if team_pw:
                    for emp in conn.execute("SELECT id FROM team_members WHERE role_type != 'admin'").fetchall():
                        conn.execute("UPDATE team_members SET password_hash = ? WHERE id = ?", (hash_password(team_pw), emp["id"]))
                admin_row = conn.execute("SELECT * FROM team_members WHERE id = ?", (existing_admin["id"],)).fetchone()
                ws_row = conn.execute("SELECT workspace_id FROM workspace_members WHERE member_id = ? LIMIT 1", (admin_row["id"],)).fetchone()
                ws_id = ws_row["workspace_id"] if ws_row else "ws-axitex"
            else:
                # Clean production first-run wizard creating the real admin and initial workspace
                admin_name = str(body.get("admin_name") or "").strip()[:100]
                admin_login = str(body.get("admin_login_id") or "").strip().lower()[:60]
                admin_email = str(body.get("admin_email") or "").strip().lower()[:120]
                ws_name = str(body.get("workspace_name") or "Primary Workspace").strip()[:100]
                client_name = str(body.get("client_name") or ws_name).strip()[:80]
                if not admin_name or not admin_login or not admin_email:
                    self._send_json(400, {"error": "admin_name, admin_login_id, and admin_email are required for first-run setup."})
                    return True
                admin_id = f"m-{uuid.uuid4().hex[:6]}"
                parts_n = admin_name.split()
                initials = ((parts_n[0][0] if parts_n else "A") + (parts_n[-1][0] if len(parts_n) > 1 else "")).upper()
                ws_id = f"ws-{uuid.uuid4().hex[:6]}"
                slug = slugify_key(ws_name) + f"-{uuid.uuid4().hex[:4]}"
                conn.execute(
                    """
                    INSERT INTO workspaces (id, slug, name, client_name, brand_color, mail_domain, settings_json, created_at)
                    VALUES (?, ?, ?, ?, '#8B1E20', 'axitex.local', '{"daily_timesheet_cap_hours": 12.0}', ?)
                    """,
                    (ws_id, slug, ws_name, client_name, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO team_members (id, login_id, password_hash, role_type, name, role, department, location, timezone, utc_offset, capacity_hours, avatar_bg, initials, email, availability, is_active, region_code)
                    VALUES (?, ?, ?, 'admin', ?, 'Workspace Admin', 'Administration', 'Global', 'UTC', 0.0, 40, '#8B1E20', ?, ?, 'Available', 1, 'GLOBAL')
                    """,
                    (admin_id, admin_login, hash_password(admin_pw), admin_name, initials, admin_email),
                )
                conn.execute(
                    "INSERT INTO workspace_members (workspace_id, member_id, role_id, is_default, joined_at) VALUES (?, ?, 'admin', 1, ?)",
                    (ws_id, admin_id, now_iso),
                )
                seed_role_permissions(conn, ws_id)
                conn.execute(
                    "INSERT INTO regional_calendars (id, workspace_id, region_code, name, work_days, timezone, created_at) VALUES (?, ?, 'GLOBAL', 'Standard (Mon–Fri)', '1,2,3,4,5', 'UTC', ?)",
                    (f"cal-{uuid.uuid4().hex[:6]}", ws_id, now_iso),
                )
                admin_row = conn.execute("SELECT * FROM team_members WHERE id = ?", (admin_id,)).fetchone()

            token = create_session(conn, admin_row["id"], ws_id)
            user = public_member(admin_row, get_assigned_projects_map(conn, ws_id), workspace_role="admin")
            user["workspace_id"] = ws_id
            record_audit(conn, ws_id, user, "auth.setup", "completed workspace first-run setup", "workspace", ws_id, after_obj={"admin_login": user["login_id"]}, ip_address=ip, user_agent=ua)
            conn.commit()
            self._send_json(201, {"token": token, "user": user})
            return True

        return False

    def _handle_post_auth(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str) -> bool:
        if path == "/api/auth/login":
            login_id = str(body.get("login_id") or "")
            password = str(body.get("password") or "")
            if not login_id.strip() or not password:
                record_audit(conn, "", None, "auth.login.failure", "login failed (missing credentials)", "session", login_id, status="failure", ip_address=ip, user_agent=ua)
                conn.commit()
                self._send_json(400, {"error": "Login ID and password are required."})
                return True
            row, err = verify_login(conn, login_id, password)
            if err or not row:
                record_audit(conn, "", {"login_id": login_id}, "auth.login.failure", "login failed", "session", login_id, status="failure", detail=err or "Invalid credentials", ip_address=ip, user_agent=ua)
                conn.commit()
                self._send_json(401, {"error": err or "Invalid Login ID or password."})
                return True
            wm = conn.execute(
                "SELECT workspace_id, role_id FROM workspace_members WHERE member_id = ? ORDER BY is_default DESC, joined_at ASC LIMIT 1",
                (row["id"],),
            ).fetchone()
            ws_id = wm["workspace_id"] if wm else ""
            ws_role = wm["role_id"] if wm else row["role_type"]
            token = create_session(conn, row["id"], ws_id)
            user = public_member(row, get_assigned_projects_map(conn, ws_id), workspace_role=ws_role)
            user["workspace_id"] = ws_id
            record_audit(conn, ws_id, user, "auth.login.success", "signed in", "session", row["id"], ip_address=ip, user_agent=ua)
            conn.commit()
            self._send_json(200, {"token": token, "user": user})
            return True

        if path == "/api/auth/password-reset/request":
            phone = normalize_recovery_phone(str(body.get("phone") or ""))
            if not phone:
                self._send_json(400, {"error": "Enter a valid phone number in international format, such as +14155552671."})
                return True
            if not is_twilio_verify_configured():
                self._send_json(503, {"error": "SMS password recovery is not configured. Contact your workspace administrator."})
                return True
            if not allow_otp_attempt("password-reset-send", phone, ip, 3):
                self._send_json(429, {"error": "Too many code requests. Wait 15 minutes before trying again."})
                return True

            member = conn.execute(
                "SELECT id, login_id, name, recovery_phone FROM team_members WHERE recovery_phone = ? AND is_active = 1",
                (phone,),
            ).fetchone()
            if member:
                try:
                    send_twilio_verification(phone)
                except TwilioVerifyError:
                    record_audit(conn, "", None, "auth.password_reset.delivery_failure", "password recovery code delivery failed", "auth", "password_reset", status="failure", ip_address=ip, user_agent=ua)
                    conn.commit()
            self._send_json(200, {"ok": True, "message": "If that number is verified on an active account, a recovery code has been sent."})
            return True

        if path == "/api/auth/password-reset/verify":
            phone = normalize_recovery_phone(str(body.get("phone") or ""))
            code = str(body.get("code") or "").strip()
            new_password = str(body.get("new_password") or "")
            if not phone or not code.isdigit() or not 4 <= len(code) <= 10 or len(new_password) < 8:
                self._send_json(400, {"error": "Enter a valid phone number, recovery code, and a password of at least 8 characters."})
                return True
            if not is_twilio_verify_configured():
                self._send_json(503, {"error": "SMS password recovery is not configured. Contact your workspace administrator."})
                return True
            if not allow_otp_attempt("password-reset-check", phone, ip, 5):
                self._send_json(429, {"error": "Too many verification attempts. Wait 15 minutes before trying again."})
                return True
            member = conn.execute(
                "SELECT id, login_id, name FROM team_members WHERE recovery_phone = ? AND is_active = 1",
                (phone,),
            ).fetchone()
            if not member:
                self._send_json(400, {"error": "The recovery code or phone number is invalid or expired."})
                return True
            try:
                verified = check_twilio_verification(phone, code)
            except TwilioVerifyError:
                self._send_json(503, {"error": "Could not verify the recovery code. Try again later."})
                return True
            if not verified:
                self._send_json(400, {"error": "The recovery code or phone number is invalid or expired."})
                return True

            conn.execute("UPDATE team_members SET password_hash = ? WHERE id = ?", (hash_password(new_password), member["id"]))
            conn.execute("DELETE FROM sessions WHERE member_id = ?", (member["id"],))
            workspace_rows = conn.execute(
                "SELECT workspace_id, role_id FROM workspace_members WHERE member_id = ?",
                (member["id"],),
            ).fetchall()
            primary_ws_id = workspace_rows[0]["workspace_id"] if workspace_rows else ""
            actor = {"id": member["id"], "login_id": member["login_id"], "name": member["name"]}
            record_audit(conn, primary_ws_id, actor, "auth.password_reset", "reset account password using verified SMS recovery", "user", member["id"], ip_address=ip, user_agent=ua)
            now_iso = _utc_now_iso()
            for admin_row in conn.execute(
                """
                SELECT DISTINCT wm.workspace_id, tm.id AS member_id
                FROM workspace_members wm
                JOIN team_members tm ON tm.id = wm.member_id
                WHERE wm.role_id = 'admin' AND tm.is_active = 1 AND tm.id != ?
                """,
                (member["id"],),
            ).fetchall():
                conn.execute(
                    """
                    INSERT INTO notifications
                    (id, workspace_id, member_id, event_type, title, body, link_type, link_id, project_id, is_read, actor_id, created_at)
                    VALUES (?, ?, ?, 'security.alert', 'Password recovery completed', ?, 'security', ?, NULL, 0, NULL, ?)
                    """,
                    (
                        f"n-{uuid.uuid4().hex[:8]}",
                        admin_row["workspace_id"],
                        admin_row["member_id"],
                        f"{member['name']} reset their account password using verified SMS recovery.",
                        member["id"],
                        now_iso,
                    ),
                )
            conn.commit()
            self._send_json(200, {"ok": True, "message": "Password reset successfully. Sign in with your new password."})
            return True

        if path == "/api/auth/logout":
            user_opt = authenticate_headers(conn, self.headers)
            revoke_session(conn, self.headers.get("Authorization", ""))
            if user_opt:
                record_audit(conn, user_opt["workspace_id"], user_opt, "auth.logout", "signed out", "session", user_opt["id"], ip_address=ip, user_agent=ua)
            conn.commit()
            self._send_json(200, {"ok": True})
            return True

        # Claim user invite token (public endpoint, #18)
        if path == "/api/invites/accept":
            tok = str(body.get("token") or "").strip()
            pw = str(body.get("password") or "")
            if not tok or len(pw) < 8:
                self._send_json(400, {"error": "Valid invite token and password (min 8 chars) are required."})
                return True
            inv = conn.execute(
                "SELECT * FROM user_invites WHERE token = ? AND accepted_at IS NULL AND expires_at > ?",
                (tok, now_iso),
            ).fetchone()
            if not inv:
                self._send_json(404, {"error": "Invite token is invalid or expired."})
                return True
            existing_m = conn.execute("SELECT * FROM team_members WHERE LOWER(login_id) = ? OR LOWER(email) = ?", (inv["login_id"].lower(), inv["email"].lower())).fetchone()
            if existing_m:
                mid = existing_m["id"]
                conn.execute("UPDATE team_members SET password_hash = ?, is_active = 1 WHERE id = ?", (hash_password(pw), mid))
            else:
                mid = f"m-{uuid.uuid4().hex[:6]}"
                parts_n = inv["name"].split()
                initials = ((parts_n[0][0] if parts_n else "U") + (parts_n[-1][0] if len(parts_n) > 1 else "")).upper()
                conn.execute(
                    """
                    INSERT INTO team_members (id, login_id, password_hash, role_type, name, role, department, location, timezone, utc_offset, capacity_hours, avatar_bg, initials, email, availability, is_active, region_code)
                    VALUES (?, ?, ?, ?, ?, 'Team Member', 'Delivery', 'Remote', 'UTC', 0.0, 40, '#8B1E20', ?, ?, 'Available', 1, 'GLOBAL')
                    """,
                    (mid, inv["login_id"], hash_password(pw), "admin" if inv["role_id"] == "admin" else "employee", inv["name"], initials, inv["email"]),
                )
            conn.execute(
                "INSERT INTO workspace_members (workspace_id, member_id, role_id, is_default, joined_at) VALUES (?, ?, ?, 1, ?) ON CONFLICT(workspace_id, member_id) DO UPDATE SET role_id = excluded.role_id",
                (inv["workspace_id"], mid, inv["role_id"], now_iso),
            )
            conn.execute("UPDATE user_invites SET accepted_at = ? WHERE id = ?", (now_iso, inv["id"]))
            m_row = conn.execute("SELECT * FROM team_members WHERE id = ?", (mid,)).fetchone()
            sess_tok = create_session(conn, mid, inv["workspace_id"])
            user = public_member(m_row, get_assigned_projects_map(conn, inv["workspace_id"]), workspace_role=inv["role_id"])
            user["workspace_id"] = inv["workspace_id"]
            record_audit(conn, inv["workspace_id"], user, "admin.invite_accepted", "accepted workspace invite", "user", mid, after_obj={"role_id": inv["role_id"]}, ip_address=ip, user_agent=ua)
            conn.commit()
            self._send_json(201, {"token": sess_tok, "user": user})
            return True

        if path == "/api/notifications/opt-out":
            token = str(body.get("token") or "").strip()
            res = opt_out_by_token(conn, token)
            if not res:
                self._send_json(404, {"error": "Invalid opt-out token."})
                return True
            conn.commit()
            self._send_json(200, {"ok": True, **res})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "webhooks" and parts[2] == "git":
            provider = parts[3].lower()
            if provider not in ("github", "gitlab"):
                self._send_json(400, {"error": "Provider must be github or gitlab."})
                return True
            user_opt = authenticate_headers(conn, self.headers)
            ws_id = (user_opt["workspace_id"] if user_opt else None) or str(body.get("workspace_id") or self.headers.get("X-Workspace-Id") or "ws-axitex")
            linked = process_git_webhook(conn, ws_id, provider, body)
            conn.commit()
            self._send_json(200, {"linked_count": len(linked), "links": linked})
            return True

        return False

    def _handle_post_workspaces(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- F10: Workspaces ----
        if path == "/api/workspaces":
            name = str(body.get("name") or "").strip()[:100]
            if not name:
                self._send_json(400, {"error": "Workspace name is required."})
                return True
            new_ws_id = f"ws-{uuid.uuid4().hex[:6]}"
            slug = slugify_key(str(body.get("slug") or name)) + f"-{uuid.uuid4().hex[:4]}"
            client_name = str(body.get("client_name") or name).strip()[:80]
            brand_color = str(body.get("brand_color") or "#8B1E20").strip()[:20]
            mail_domain = str(body.get("mail_domain") or f"{slug}.axitex.local").strip()[:80]
            conn.execute(
                """
                INSERT INTO workspaces (id, slug, name, client_name, brand_color, mail_domain, settings_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, '{"daily_timesheet_cap_hours": 12.0}', ?)
                """,
                (new_ws_id, slug, name, client_name, brand_color, mail_domain, now_iso),
            )
            conn.execute(
                "INSERT INTO workspace_members (workspace_id, member_id, role_id, is_default, joined_at) VALUES (?, ?, 'admin', 0, ?)",
                (new_ws_id, user["id"], now_iso),
            )
            seed_role_permissions(conn, new_ws_id)
            if user.get("session_token"):
                conn.execute("UPDATE sessions SET active_workspace_id = ? WHERE token = ?", (new_ws_id, user["session_token"]))
            record_audit(conn, new_ws_id, user, "workspace.create", "created workspace", "workspace", new_ws_id, after_obj={"name": name, "client_name": client_name}, ip_address=ip)
            conn.commit()
            user["workspace_id"] = new_ws_id
            user["workspace_role"] = "admin"
            self._send_json(201, {"id": new_ws_id, "workspace": compute_workspace_payload(conn, user, new_ws_id)})
            return True

        if path == "/api/workspaces/switch":
            target_ws = str(body.get("workspace_id") or "").strip()
            wm = conn.execute(
                "SELECT role_id FROM workspace_members WHERE workspace_id = ? AND member_id = ?",
                (target_ws, user["id"]),
            ).fetchone()
            if not wm:
                self._send_json(403, {"error": "You do not belong to that workspace."})
                return True
            if user.get("session_token"):
                conn.execute("UPDATE sessions SET active_workspace_id = ? WHERE token = ?", (target_ws, user["session_token"]))
            conn.commit()
            user["workspace_id"] = target_ws
            user["workspace_role"] = normalize_role_id(wm["role_id"])
            self._send_json(200, {"workspace_id": target_ws, "workspace": compute_workspace_payload(conn, user, target_ws)})
            return True

        # ---- User Create / Invite / Membership (#18) ----
        if path in ("/api/workspaces/current/members", "/api/admin/users"):
            if not has_permission(conn, user, "admin.manage_users", ws_id) and not has_permission(conn, user, "workspace.manage", ws_id):
                self._send_json(403, {"error": "Permission 'admin.manage_users' or 'workspace.manage' required."})
                return True
            role_id = normalize_role_id(body.get("role_id") or "team_member")
            member_id = str(body.get("member_id") or "").strip()
            if member_id:
                mem = conn.execute("SELECT id, name, login_id FROM team_members WHERE id = ?", (member_id,)).fetchone()
                if not mem:
                    self._send_json(404, {"error": "Account not found."})
                    return True
            else:
                login_id = str(body.get("login_id") or "").strip().lower()
                name = str(body.get("name") or "").strip()
                email = str(body.get("email") or (f"{login_id}@axitex.io" if login_id else "")).strip()
                pw = str(body.get("password") or "")
                if not login_id or not name:
                    self._send_json(400, {"error": "member_id or (login_id and name) required."})
                    return True
                if pw and len(pw) < 8:
                    self._send_json(400, {"error": "Password must be at least 8 characters."})
                    return True
                if conn.execute("SELECT 1 FROM team_members WHERE LOWER(login_id) = ?", (login_id,)).fetchone():
                    self._send_json(409, {"error": "Login ID already exists."})
                    return True
                member_id = f"m-{uuid.uuid4().hex[:6]}"
                parts_n = name.split()
                initials = ((parts_n[0][0] if parts_n else "A") + (parts_n[-1][0] if len(parts_n) > 1 else "")).upper()
                conn.execute(
                    """
                    INSERT INTO team_members (id, login_id, password_hash, role_type, name, role, department, location, timezone, utc_offset, capacity_hours, avatar_bg, initials, email, availability, is_active, region_code)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'Remote', 'UTC', 0.0, 40, '#8B1E20', ?, ?, 'Available', 1, ?)
                    """,
                    (
                        member_id, login_id, hash_password(pw) if pw else "",
                        "admin" if role_id == "admin" else "employee",
                        name, str(body.get("title") or "Team Member"), str(body.get("department") or "Delivery"),
                        initials, email, str(body.get("region_code") or "GLOBAL").upper(),
                    ),
                )
            conn.execute(
                """
                INSERT INTO workspace_members (workspace_id, member_id, role_id, is_default, joined_at)
                VALUES (?, ?, ?, 0, ?)
                ON CONFLICT(workspace_id, member_id) DO UPDATE SET role_id = excluded.role_id
                """,
                (ws_id, member_id, role_id, now_iso),
            )
            record_audit(conn, ws_id, user, "admin.user_create", f"added user with role {role_id}", "user", member_id, after_obj={"role_id": role_id}, ip_address=ip)
            log_activity(conn, user["id"], f"added workspace member ({role_id})", "workspace", member_id, None, ws_id)
            conn.commit()
            self._send_json(201, {"member_id": member_id, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path == "/api/admin/users/invite":
            if not has_permission(conn, user, "admin.manage_users", ws_id):
                self._send_json(403, {"error": "Permission 'admin.manage_users' required."})
                return True
            email = str(body.get("email") or "").strip().lower()
            name = str(body.get("name") or "").strip()
            login_id = str(body.get("login_id") or (email.split("@")[0] if "@" in email else "")).strip().lower()
            role_id = normalize_role_id(body.get("role_id") or "team_member")
            if not email or not name or not login_id:
                self._send_json(400, {"error": "email, name, and login_id are required."})
                return True
            inv_id = f"inv-{uuid.uuid4().hex[:8]}"
            inv_tok = f"axinv_{secrets.token_urlsafe(20)}"
            exp_iso = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
            conn.execute(
                """
                INSERT INTO user_invites (id, workspace_id, email, name, login_id, role_id, token, invited_by, expires_at, accepted_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (inv_id, ws_id, email, name, login_id, role_id, inv_tok, user["id"], exp_iso, now_iso),
            )
            _send_smtp_or_outbox(
                conn, ws_id, email, "You are invited to Axitex Project Hub",
                f"Hello {name},\n\n{user['name']} invited you to join workspace {ws_id} as '{role_id}'.\nInvite Token: {inv_tok}\nUse POST /api/invites/accept to activate your account.",
            )
            record_audit(conn, ws_id, user, "admin.user_invite", f"invited {email} as {role_id}", "invite", inv_id, after_obj={"email": email, "role_id": role_id}, ip_address=ip)
            conn.commit()
            self._send_json(201, {"invite_id": inv_id, "invite_token": inv_tok, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path == "/api/ai/chat":
            msg = str(body.get("message") or "").strip()
            if not msg:
                self._send_json(400, {"error": "Please enter a question for Estimate Ai."})
                return True
            ws_data = compute_workspace_payload(conn, user, ws_id)
            status_code, ai_payload = ask_axitex_ai(msg, body.get("history") or [], ws_data)
            record_audit(
                conn, ws_id, user, "ai.chat", "queried Estimate Ai", "ai", ws_id,
                after_obj={"prompt_preview": msg[:120], "status_code": status_code},
                status="success" if status_code == 200 else "failure",
                ip_address=ip, user_agent=ua,
            )
            conn.commit()
            self._send_json(status_code, ai_payload)
            return True

        if len(parts) == 5 and parts[0] == "api" and parts[1] == "admin" and parts[2] == "users" and parts[4] == "password":
            if not has_permission(conn, user, "admin.manage_users", ws_id):
                self._send_json(403, {"error": "Permission 'admin.manage_users' required."})
                return True
            target_id = parts[3]
            new_pw = str(body.get("password") or "")
            if len(new_pw) < 8:
                self._send_json(400, {"error": "Password must be at least 8 characters."})
                return True
            target = conn.execute("SELECT id, name, login_id FROM team_members WHERE id = ?", (target_id,)).fetchone()
            if not target:
                self._send_json(404, {"error": "Team member not found."})
                return True
            conn.execute("UPDATE team_members SET password_hash = ? WHERE id = ?", (hash_password(new_pw), target_id))
            if target_id != user["id"]:
                conn.execute("DELETE FROM sessions WHERE member_id = ?", (target_id,))
            record_audit(conn, ws_id, user, "admin.password_change", f"updated password for {target['login_id']}", "user", target_id, ip_address=ip)
            log_activity(conn, user["id"], "updated login credentials for", "user", target["name"], None, ws_id)
            conn.commit()
            self._send_json(200, {"ok": True, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        return False

    def _handle_post_eod(
        self,
        conn: sqlite3.Connection,
        path: str,
        parts: list[str],
        body: dict[str, Any],
        now_iso: str,
        today_str: str,
        ip: str,
        ua: str,
        user: dict[str, Any],
        ws_id: str,
        accessible_pids: set[str],
        can_view_all: bool,
    ) -> bool:
        if len(parts) != 4 or parts[:2] != ["api", "projects"] or parts[3] != "eod":
            return False

        project_id = parts[2]
        project = conn.execute(
            "SELECT * FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL",
            (project_id, ws_id),
        ).fetchone()
        if not project:
            self._send_json(404, {"error": "Project not found."})
            return True
        is_project_lead = project["lead_id"] == user["id"]
        can_manage_eod = (
            is_project_lead
            or has_permission(conn, user, "project.manage_members", ws_id, project_id)
        )
        if not can_view_all and project_id not in accessible_pids and not can_manage_eod:
            self._send_json(403, {"error": "No access to this project."})
            return True
        is_eod_member = conn.execute(
            """
            SELECT 1
            FROM team_members tm
            JOIN workspace_members wm ON wm.member_id = tm.id AND wm.workspace_id = ?
            LEFT JOIN project_members pm ON pm.project_id = ? AND pm.member_id = tm.id
            WHERE tm.id = ? AND tm.is_active = 1
              AND (pm.member_id IS NOT NULL OR ? = tm.id)
            """,
            (ws_id, project_id, user["id"], project["lead_id"]),
        ).fetchone()
        if not is_eod_member and not can_view_all and not can_manage_eod:
            self._send_json(403, {"error": "Only active project members, project leads, and project managers can submit EOD updates."})
            return True

        update_date = _validate_iso_date(body.get("date") or today_str)
        if not update_date:
            self._send_json(400, {"error": "A valid update date is required."})
            return True
        if update_date > today_str:
            self._send_json(400, {"error": "EOD updates cannot be dated in the future."})
            return True

        done_today = body.get("done_today")
        blockers = body.get("blockers")
        plan_tomorrow = body.get("plan_tomorrow")
        if not isinstance(done_today, str) or not isinstance(plan_tomorrow, str):
            self._send_json(400, {"error": "'done_today' and 'plan_tomorrow' must be text."})
            return True
        if blockers is not None and not isinstance(blockers, str):
            self._send_json(400, {"error": "'blockers' must be text."})
            return True

        try:
            update = save_eod_update(
                conn,
                ws_id,
                project_id,
                user["id"],
                update_date,
                done_today,
                blockers,
                plan_tomorrow,
                body.get("linked_task_ids", []),
                now_iso,
            )
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return True

        record_audit(
            conn,
            ws_id,
            user,
            "eod.submit",
            f"submitted EOD update for {project['code']} on {update_date}",
            "eod_update",
            update["id"],
            after_obj={
                "project_id": project_id,
                "date": update_date,
                "timesheet_hours": update["timesheet_hours"],
                "linked_task_ids": json.loads(update["linked_task_ids_json"]),
            },
            ip_address=ip,
            user_agent=ua,
        )
        conn.commit()
        self._send_json(200, {"update": update})
        return True

    def _handle_post_projects(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- Retention Policy Apply (#14) ----
        if path == "/api/admin/retention/apply":
            if not has_permission(conn, user, "workspace.manage", ws_id):
                self._send_json(403, {"error": "Permission 'workspace.manage' required."})
                return True
            summary = apply_retention_policy(conn, ws_id, user)
            conn.commit()
            self._send_json(200, {"summary": summary, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        # ---- Projects (Create, Archive, Restore) ----
        if path == "/api/projects":
            if not has_permission(conn, user, "project.create", ws_id):
                self._send_json(403, {"error": "Permission 'project.create' required to create new projects."})
                return True
            pid = f"p-{uuid.uuid4().hex[:6]}"
            proj_cnt = conn.execute("SELECT COUNT(*) FROM projects WHERE workspace_id = ?", (ws_id,)).fetchone()[0]
            code = str(body.get("code") or f"AX-{205 + proj_cnt}").strip()[:20]
            name = str(body.get("name") or "").strip()[:120]
            if not name:
                self._send_json(400, {"error": "Project name is required."})
                return True
            start_d = _validate_iso_date(body.get("start_date") or today_str)
            end_d = _validate_iso_date(body.get("end_date") or (date.today() + timedelta(days=28)).isoformat())
            if not start_d or not end_d or start_d > end_d:
                self._send_json(400, {"error": "Valid start_date and end_date (start <= end) are required."})
                return True
            raw_effort = body.get("estimated_effort_hours")
            if raw_effort is None or raw_effort == "":
                raw_effort = body.get("budget_hours", 180)
            try:
                effort_hours = round(float(raw_effort), 1)
            except (TypeError, ValueError):
                effort_hours = -1.0
            if not (1.0 <= effort_hours <= 100000.0):
                self._send_json(400, {"error": "Estimated Project Effort (Hours) must be between 1 and 100,000."})
                return True
            raw_fin = body.get("financial_budget")
            financial_budget = None
            if raw_fin is not None and str(raw_fin).strip() != "":
                try:
                    fb = round(float(raw_fin), 2)
                except (TypeError, ValueError):
                    fb = -1.0
                if not (0.0 <= fb <= 1000000000.0):
                    self._send_json(400, {"error": "Financial budget must be a valid non-negative monetary amount."})
                    return True
                financial_budget = fb
            currency_code = str(body.get("currency_code") or "USD").strip().upper()
            if currency_code not in VALID_CURRENCIES:
                self._send_json(400, {"error": "Currency code must be one of USD, INR, EUR, GBP, AUD, CAD, SGD."})
                return True
            lead_id = str(body.get("lead_id") or user["id"]).strip()
            if not conn.execute("SELECT 1 FROM workspace_members WHERE workspace_id = ? AND member_id = ?", (ws_id, lead_id)).fetchone():
                lead_id = user["id"]
            approver_id = str(body.get("approver_id") or lead_id).strip()
            if not conn.execute("SELECT 1 FROM workspace_members WHERE workspace_id = ? AND member_id = ?", (ws_id, approver_id)).fetchone():
                approver_id = lead_id

            conn.execute(
                """
                INSERT INTO projects (id, workspace_id, code, name, client, status, color, start_date, end_date, budget_hours, financial_budget, currency_code, description, lead_id, approver_id, archived_at, archived_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
                """,
                (
                    pid, ws_id, code, name, str(body.get("client") or "Internal").strip()[:80],
                    str(body.get("status") or "On Track").strip()[:30], str(body.get("color") or "#8B1E20").strip()[:20],
                    start_d, end_d, effort_hours, financial_budget, currency_code,
                    str(body.get("description") or "").strip()[:500], lead_id, approver_id, now_iso,
                ),
            )
            member_ids = set(body.get("member_ids") or [])
            member_ids.add(user["id"])
            member_ids.add(lead_id)
            member_ids.add(approver_id)
            for mid in member_ids:
                prole = "project_manager" if mid == lead_id else ("approver" if mid == approver_id and mid != lead_id else None)
                conn.execute(
                    "INSERT OR IGNORE INTO project_members (project_id, member_id, project_role) VALUES (?, ?, ?)",
                    (pid, str(mid), prole),
                )
            record_audit(conn, ws_id, user, "project.create", f"created project {code}", "project", pid, after_obj={"name": name, "lead_id": lead_id, "approver_id": approver_id}, ip_address=ip)
            log_activity(conn, user["id"], "created project", "project", name, pid, ws_id)
            conn.commit()
            self._send_json(201, {"id": pid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "archive":
            pid = parts[2]
            proj = conn.execute("SELECT * FROM projects WHERE id = ? AND workspace_id = ?", (pid, ws_id)).fetchone()
            if not proj:
                self._send_json(404, {"error": "Project not found."})
                return True
            if not has_permission(conn, user, "project.edit", ws_id, pid):
                self._send_json(403, {"error": "Permission 'project.edit' required to archive projects."})
                return True
            conn.execute("UPDATE projects SET archived_at = ?, archived_by = ? WHERE id = ?", (now_iso, user["id"], pid))
            conn.execute("UPDATE tasks SET archived_at = ?, archived_by = ? WHERE project_id = ? AND archived_at IS NULL", (now_iso, user["id"], pid))
            record_audit(conn, ws_id, user, "project.archive", f"archived project {proj['code']}", "project", pid, before_obj={"archived_at": None}, after_obj={"archived_at": now_iso}, ip_address=ip)
            conn.commit()
            self._send_json(200, {"archived": pid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "restore":
            pid = parts[2]
            proj = conn.execute("SELECT * FROM projects WHERE id = ? AND workspace_id = ?", (pid, ws_id)).fetchone()
            if not proj:
                self._send_json(404, {"error": "Project not found."})
                return True
            if not has_permission(conn, user, "project.edit", ws_id, pid):
                self._send_json(403, {"error": "Permission 'project.edit' required."})
                return True
            conn.execute("UPDATE projects SET archived_at = NULL, archived_by = NULL WHERE id = ?", (pid,))
            conn.execute("UPDATE tasks SET archived_at = NULL, archived_by = NULL WHERE project_id = ?", (pid,))
            record_audit(conn, ws_id, user, "project.restore", f"restored project {proj['code']}", "project", pid, before_obj={"archived_at": proj["archived_at"]}, after_obj={"archived_at": None}, ip_address=ip)
            conn.commit()
            self._send_json(200, {"restored": pid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "setup-items":
            pid = parts[2]
            proj = conn.execute("SELECT * FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (pid, ws_id)).fetchone()
            if not proj:
                self._send_json(404, {"error": "Project not found."})
                return True
            if not has_permission(conn, user, "task.create", ws_id, pid):
                self._send_json(403, {"error": "Permission 'task.create' required."})
                return True
            items = body.get("items")
            if not isinstance(items, list) or len(items) == 0 or len(items) > 25:
                self._send_json(400, {"error": "Provide between 1 and 25 deliverables or milestones."})
                return True
            max_pos = conn.execute("SELECT COALESCE(MAX(position), -1) FROM tasks WHERE workspace_id = ? AND status = 'planned'", (ws_id,)).fetchone()[0]
            created_ids: list[str] = []
            for idx, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                title = str(item.get("title") or "").strip()[:140]
                if not title:
                    self._send_json(400, {"error": f"Item #{idx + 1} requires a title."})
                    return True
                item_type = str(item.get("item_type") or item.get("kind") or "deliverable").strip().lower()
                is_mile = 1 if item_type == "milestone" else 0
                phase_tag = str(item.get("phase_tag") or item.get("phase") or ("Milestone" if is_mile else "Deliverable")).strip()[:60]
                assignee_id = str(item.get("assignee_id") or proj["lead_id"] or user["id"]).strip()
                if not conn.execute("SELECT id FROM team_members WHERE id = ?", (assignee_id,)).fetchone():
                    assignee_id = user["id"]
                if is_mile:
                    target_d = _validate_iso_date(item.get("target_date") or item.get("due_date") or proj["end_date"])
                    if not target_d:
                        self._send_json(400, {"error": f"Milestone '{title}' requires a valid target date."})
                        return True
                    s_date, d_date, est_h = target_d, target_d, 0.0
                else:
                    s_date = _validate_iso_date(item.get("start_date") or proj["start_date"])
                    d_date = _validate_iso_date(item.get("due_date") or proj["end_date"])
                    if not s_date or not d_date or s_date > d_date:
                        self._send_json(400, {"error": f"Deliverable '{title}' requires valid start and due dates."})
                        return True
                    est_h = round(float(item.get("estimated_hours", 8)), 1)
                priority = str(item.get("priority") or ("high" if is_mile else "medium")).strip().lower()
                if priority not in ("low", "medium", "high", "critical"):
                    priority = "medium"
                tid = f"t-{uuid.uuid4().hex[:6]}"
                conn.execute(
                    """
                    INSERT INTO tasks (id, workspace_id, project_id, title, description, status, priority, assignee_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, updated_at)
                    VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, 0, ?, 0.0, ?, NULL, ?, ?, ?)
                    """,
                    (tid, ws_id, pid, title, str(item.get("description") or "").strip()[:400], priority, assignee_id, s_date, d_date, est_h, is_mile, max_pos + 1 + idx, phase_tag, now_iso),
                )
                conn.execute("INSERT OR IGNORE INTO project_members (project_id, member_id) VALUES (?, ?)", (pid, assignee_id))
                created_ids.append(tid)
            log_activity(conn, user["id"], f"linked {len(created_ids)} milestone/deliverable items to", "project", proj["name"], pid, ws_id)
            conn.commit()
            self._send_json(201, {"created_ids": created_ids, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "custom-fields":
            pid = parts[2]
            proj = conn.execute("SELECT id FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (pid, ws_id)).fetchone()
            if not proj:
                self._send_json(404, {"error": "Project not found."})
                return True
            if not has_permission(conn, user, "workflow.manage", ws_id, pid):
                self._send_json(403, {"error": "Permission 'workflow.manage' required."})
                return True
            fname = str(body.get("name") or "").strip()[:80]
            ftype = str(body.get("field_type") or "text").strip().lower()
            if not fname or ftype not in VALID_CUSTOM_FIELD_TYPES:
                self._send_json(400, {"error": "Valid field name and field_type (text, number, date, dropdown) required."})
                return True
            fkey = slugify_key(str(body.get("field_key") or fname))
            if conn.execute("SELECT 1 FROM custom_fields WHERE project_id = ? AND field_key = ?", (pid, fkey)).fetchone():
                fkey = f"{fkey}_{uuid.uuid4().hex[:3]}"
            opts = body.get("options") or []
            if isinstance(opts, str):
                opts = [o.strip() for o in opts.split(",") if o.strip()]
            cfid = f"cf-{uuid.uuid4().hex[:6]}"
            max_p = conn.execute("SELECT COALESCE(MAX(position), -1) FROM custom_fields WHERE project_id = ?", (pid,)).fetchone()[0]
            conn.execute(
                """
                INSERT INTO custom_fields (id, workspace_id, project_id, name, field_key, field_type, options_json, required, position, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cfid, ws_id, pid, fname, fkey, ftype, json.dumps(opts), 1 if body.get("required") else 0, max_p + 1, now_iso),
            )
            conn.commit()
            self._send_json(201, {"id": cfid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        return False

    def _handle_post_tasks_and_attachments(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- Create Task / Subtask ----
        if path in ("/api/tasks", "/api/v1/tasks") or (len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "subtasks"):
            parent_task_id = body.get("parent_task_id")
            if len(parts) == 4 and parts[3] == "subtasks":
                parent_task_id = parts[2]

            title = str(body.get("title") or "").strip()
            project_id = str(body.get("project_id") or "").strip()
            if parent_task_id:
                pt = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (parent_task_id, ws_id)).fetchone()
                if not pt:
                    self._send_json(404, {"error": "Parent task not found in workspace."})
                    return True
                if not project_id:
                    project_id = pt["project_id"]
                elif project_id != pt["project_id"]:
                    self._send_json(400, {"error": "Subtask must belong to the same project as its parent task."})
                    return True

            if not title or not project_id:
                self._send_json(400, {"error": "Task title and project_id are required"})
                return True
            if not conn.execute("SELECT 1 FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (project_id, ws_id)).fetchone():
                self._send_json(404, {"error": "Active project not found in workspace."})
                return True
            if not can_view_all and project_id not in accessible_pids:
                self._send_json(403, {"error": "You can only create tasks inside your assigned projects."})
                return True
            if not has_permission(conn, user, "task.create", ws_id, project_id):
                self._send_json(403, {"error": "Permission 'task.create' denied for this project."})
                return True

            status = str(body.get("status") or "planned")
            assignee_id = str(body.get("assignee_id") or user["id"])
            if assignee_id != user["id"] and not has_permission(conn, user, "task.reassign", ws_id, project_id):
                # Allow project creator/PM or fallback to self if user lacks task.reassign
                assignee_id = assignee_id if has_permission(conn, user, "task.create", ws_id, project_id) else user["id"]
            reviewer_id = body.get("reviewer_id") or None
            is_mile = 1 if body.get("is_milestone") else 0
            raw_due = str(body.get("due_date") or (date.today() + timedelta(days=7)).isoformat())
            raw_start = raw_due if is_mile else str(body.get("start_date") or today_str)
            if raw_start > raw_due:
                self._send_json(400, {"error": "start_date cannot be after due_date."})
                return True
            raw_est = 0.0 if is_mile else (float(body["estimated_hours"]) if body.get("estimated_hours") is not None else 8.0)

            custom_vals, cf_err = validate_custom_values(conn, project_id, body.get("custom_values"), enforce_always_required=True)
            if cf_err:
                self._send_json(400, {"error": cf_err})
                return True

            candidate = {
                "description": body.get("description") or "",
                "assignee_id": assignee_id,
                "reviewer_id": reviewer_id,
                "due_date": raw_due,
                "start_date": raw_start,
                "estimated_hours": raw_est,
                "is_milestone": is_mile,
                "priority": body.get("priority") or "medium",
                "tags": body.get("tags") or "General",
            }
            wf_err = validate_workflow_transition_and_requirements(conn, project_id, None, status, candidate, custom_vals)
            if wf_err:
                self._send_json(400, {"error": wf_err})
                return True

            tid = f"t-{uuid.uuid4().hex[:6]}"
            max_pos = conn.execute(
                "SELECT COALESCE(MAX(position), -1) FROM tasks WHERE workspace_id = ? AND status = ?", (ws_id, status)
            ).fetchone()[0]
            progress_value = body.get("progress")
            if progress_value is None:
                progress_value = 100 if status == "completed" else 0
            progress = max(0, min(100, int(progress_value)))

            conn.execute(
                """
                INSERT INTO tasks (id, workspace_id, project_id, parent_task_id, title, description, status, priority, assignee_id, reviewer_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, custom_values_json, recurrence_rule, archived_at, archived_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
                """,
                (
                    tid, ws_id, project_id, parent_task_id, title, body.get("description") or "", status,
                    body.get("priority") or "medium", assignee_id, reviewer_id,
                    raw_start, raw_due, progress, raw_est, 0.0,
                    is_mile, body.get("depends_on") or None, max_pos + 1, body.get("tags") or "General",
                    json.dumps(custom_vals), body.get("recurrence_rule") or None, now_iso,
                ),
            )
            if parent_task_id:
                recompute_task_rollup(conn, parent_task_id)
            log_activity(conn, user["id"], "added subtask" if parent_task_id else "added task", "task", title, project_id, ws_id)
            record_audit(conn, ws_id, user, "task.create", f"created task '{title}'", "task", tid, after_obj={"title": title, "project_id": project_id, "status": status, "assignee_id": assignee_id, "progress": progress}, ip_address=ip)

            if assignee_id and assignee_id != user["id"]:
                dispatch_notification(
                    conn, ws_id, assignee_id, "assigned",
                    f"Assigned: {title}",
                    f"{user['name']} assigned you to '{title}' (due {raw_due}).",
                    link_type="task", link_id=tid, project_id=project_id, actor_id=user["id"],
                )
            emit_webhook_event(conn, ws_id, "task.created", {"task_id": tid, "project_id": project_id, "title": title, "status": status})
            send_chat_alerts(conn, ws_id, f"New Task: {title}", f"Assigned to {assignee_id} · Due {raw_due}")
            conn.commit()
            created_task = enrich_task_dict(conn, conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone())
            self._send_json(201, self._write_resp(conn, user, ws_id, {"id": tid, "task": created_task}, project_id=project_id, include_ws=inc_ws))
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "checklist":
            tid = parts[2]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not can_view_all and task["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "No project access."})
                return True
            if not has_permission(conn, user, "task.edit", ws_id, task["project_id"]):
                self._send_json(403, {"error": "Permission 'task.edit' required."})
                return True
            title = str(body.get("title") or "").strip()[:200]
            if not title:
                self._send_json(400, {"error": "Checklist item title is required."})
                return True
            assignee_id = str(body.get("assignee_id") or "").strip() or None
            due_d = _validate_iso_date(body.get("due_date")) if body.get("due_date") else None
            weight = float(body.get("effort_weight") or 1.0)
            if weight <= 0:
                weight = 1.0
            cid = f"chk-{uuid.uuid4().hex[:6]}"
            max_p = conn.execute("SELECT COALESCE(MAX(position), -1) FROM task_checklist_items WHERE task_id = ?", (tid,)).fetchone()[0]
            conn.execute(
                """
                INSERT INTO task_checklist_items (id, workspace_id, task_id, title, is_done, assignee_id, due_date, position, effort_weight, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cid, ws_id, tid, title, 1 if body.get("is_done") else 0, assignee_id, due_d, max_p + 1, weight, now_iso, now_iso),
            )
            recompute_task_rollup(conn, tid)
            if assignee_id and assignee_id != user["id"]:
                dispatch_notification(
                    conn, ws_id, assignee_id, "assigned",
                    f"Checklist item assigned: {title}",
                    f"{user['name']} assigned checklist item '{title}' on task '{task['title']}'.",
                    link_type="task", link_id=tid, project_id=task["project_id"], actor_id=user["id"],
                )
            conn.commit()
            updated_task = conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone()
            self._send_json(201, self._write_resp(conn, user, ws_id, {"id": cid, "details": self._build_task_details(conn, ws_id, updated_task)}, project_id=task["project_id"], include_ws=inc_ws))
            return True

        if (len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "comments") or (
            len(parts) == 5 and parts[0] == "api" and parts[1] == "v1" and parts[2] == "tasks" and parts[4] == "comments"
        ):
            tid = parts[2] if parts[1] == "tasks" else parts[3]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not can_view_all and task["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "You do not have access to this project."})
                return True
            if not has_permission(conn, user, "task.comment", ws_id, task["project_id"]):
                self._send_json(403, {"error": "Permission 'task.comment' denied."})
                return True
            comment_body = str(body.get("body") or body.get("message") or "").strip()
            if not comment_body:
                self._send_json(400, {"error": "Comment text cannot be empty."})
                return True
            mentioned_ids, ignored_mentions = extract_mention_member_ids(conn, ws_id, task["project_id"], comment_body)
            cid = f"cmt-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO task_comments (id, workspace_id, project_id, task_id, author_id, body, mentions_json, edited_at, deleted_at, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, 'web', ?)
                """,
                (cid, ws_id, task["project_id"], tid, user["id"], comment_body[:2000], json.dumps(mentioned_ids), now_iso),
            )
            for mid in mentioned_ids:
                if mid != user["id"]:
                    dispatch_notification(
                        conn, ws_id, mid, "mentioned",
                        f"{user['name']} mentioned you on {task['title']}",
                        comment_body[:240], link_type="task", link_id=tid, project_id=task["project_id"], actor_id=user["id"],
                    )
            log_activity(conn, user["id"], "commented on", "task", task["title"], task["project_id"], ws_id)
            emit_webhook_event(conn, ws_id, "comment.created", {"comment_id": cid, "task_id": tid, "author_id": user["id"], "mentions": mentioned_ids})
            conn.commit()
            self._send_json(
                201,
                self._write_resp(
                    conn, user, ws_id,
                    {"id": cid, "mentions": mentioned_ids, "ignored_mentions": ignored_mentions, "details": self._build_task_details(conn, ws_id, task)},
                    project_id=task["project_id"], include_ws=inc_ws,
                ),
            )
            return True

        if path == "/api/attachments":
            task_id = str(body.get("task_id") or "").strip() or None
            comment_id = str(body.get("comment_id") or "").strip() or None
            project_id = str(body.get("project_id") or "").strip()
            if task_id and not project_id:
                t = conn.execute("SELECT project_id FROM tasks WHERE id = ? AND workspace_id = ?", (task_id, ws_id)).fetchone()
                if t:
                    project_id = t["project_id"]
            if not project_id:
                self._send_json(400, {"error": "project_id or valid task_id is required."})
                return True
            if not can_view_all and project_id not in accessible_pids:
                self._send_json(403, {"error": "You do not have access to this project."})
                return True
            if not has_permission(conn, user, "attachment.upload", ws_id, project_id):
                self._send_json(403, {"error": "Permission 'attachment.upload' denied."})
                return True
            fname, mtype, data, dec_err = decode_attachment_payload(body)
            if dec_err:
                self._send_json(400, {"error": dec_err})
                return True
            att, err, code = save_attachment_file(conn, ws_id, project_id, user["id"], fname, mtype, data, task_id=task_id, comment_id=comment_id)
            if err:
                record_audit(conn, ws_id, user, "attachment.blocked", "attachment upload rejected", "attachment", fname, status="blocked", detail=err, ip_address=ip)
                conn.commit()
                self._send_json(code, {"error": err})
                return True
            if att is None:
                raise RuntimeError("Attachment storage returned no record without an error.")
            log_activity(conn, user["id"], "attached file", "attachment", att["original_name"], project_id, ws_id)
            record_audit(conn, ws_id, user, "attachment.upload", "uploaded file attachment", "attachment", att["id"], after_obj={"filename": att["original_name"], "size": att["size_bytes"]}, ip_address=ip)
            conn.commit()
            details = None
            if task_id:
                trow = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
                if trow:
                    details = self._build_task_details(conn, ws_id, trow)
            self._send_json(201, self._write_resp(conn, user, ws_id, {"attachment": att, "details": details}, project_id=project_id, include_ws=inc_ws))
            return True

        return False

    def _handle_post_timesheets(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- Timesheet Period Locks (#14) ----
        if path == "/api/timesheets/locks":
            if not has_permission(conn, user, "timesheet.approve", ws_id) and not has_permission(conn, user, "workspace.manage", ws_id):
                self._send_json(403, {"error": "Permission 'timesheet.approve' or 'workspace.manage' required."})
                return True
            ps = _validate_iso_date(body.get("period_start"))
            pe = _validate_iso_date(body.get("period_end"))
            if not ps or not pe or ps > pe:
                self._send_json(400, {"error": "Valid period_start and period_end (start <= end) required."})
                return True
            lid = f"lock-{uuid.uuid4().hex[:6]}"
            reason = str(body.get("reason") or "Closed billing period").strip()[:160]
            conn.execute(
                "INSERT INTO timesheet_period_locks (id, workspace_id, period_start, period_end, locked_by, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (lid, ws_id, ps, pe, user["id"], reason, now_iso),
            )
            record_audit(conn, ws_id, user, "timesheet.period_lock", f"locked timesheet period {ps}..{pe}", "timesheet_period_lock", lid, after_obj={"period_start": ps, "period_end": pe, "reason": reason}, ip_address=ip)
            conn.commit()
            lock_row = dict(conn.execute("SELECT * FROM timesheet_period_locks WHERE id = ?", (lid,)).fetchone())
            self._send_json(201, {"id": lid, "lock": lock_row, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        # ---- Timesheet Create with Rules (#14, #19) ----
        if path == "/api/timesheets":
            project_id = str(body.get("project_id") or "")
            hours = round(float(body.get("hours") or 0), 2)
            work_date = _validate_iso_date(body.get("work_date") or today_str)
            if not project_id or hours <= 0 or not work_date:
                self._send_json(400, {"error": "Valid project_id, work_date, and positive hours are required."})
                return True
            if not conn.execute("SELECT 1 FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (project_id, ws_id)).fetchone():
                self._send_json(404, {"error": "Active project not found."})
                return True
            if not can_view_all and project_id not in accessible_pids:
                self._send_json(403, {"error": "You can only log timesheets on your assigned projects."})
                return True
            if not has_permission(conn, user, "timesheet.log", ws_id, project_id):
                self._send_json(403, {"error": "Permission 'timesheet.log' denied."})
                return True

            lock_err = self._check_period_locked(conn, ws_id, work_date)
            if lock_err:
                self._send_json(409, {"error": lock_err})
                return True

            can_approve = self._can_approve_project_timesheets(conn, user, ws_id, project_id)
            member_id = str(body.get("member_id")) if can_approve and body.get("member_id") else user["id"]
            status = str(body.get("status") or "submitted")
            if status not in ("draft", "submitted", "approved"):
                status = "submitted"
            if not can_approve and status == "approved":
                status = "submitted"
            task_id = body.get("task_id") or None
            notes = str(body.get("notes") or "").strip()
            idem_key = str(body.get("idempotency_key") or "").strip() or None

            # Duplicate prevention
            if idem_key:
                dup_k = conn.execute("SELECT id FROM timesheets WHERE workspace_id = ? AND idempotency_key = ?", (ws_id, idem_key)).fetchone()
                if dup_k:
                    self._send_json(409, {"error": "Duplicate timesheet submission (matching idempotency_key)."})
                    return True
            dup_row = conn.execute(
                """
                SELECT id FROM timesheets
                WHERE workspace_id = ? AND member_id = ? AND project_id = ?
                  AND COALESCE(task_id, '') = ? AND work_date = ? AND hours = ?
                  AND LOWER(TRIM(notes)) = LOWER(?)
                """,
                (ws_id, member_id, project_id, task_id or "", work_date, hours, notes),
            ).fetchone()
            if dup_row:
                self._send_json(409, {"error": "Duplicate timesheet entry already exists for this date, task, and hours."})
                return True

            # Daily hour cap enforcement
            daily_cap = self._get_daily_ts_cap(conn, ws_id)
            existing_day_h = conn.execute(
                "SELECT COALESCE(SUM(hours), 0) FROM timesheets WHERE workspace_id = ? AND member_id = ? AND work_date = ? AND status != 'returned'",
                (ws_id, member_id, work_date),
            ).fetchone()[0]
            if round(float(existing_day_h) + hours, 2) > daily_cap:
                self._send_json(400, {"error": f"Daily hour cap exceeded: {existing_day_h:.2f}h already logged on {work_date}; adding {hours:.2f}h exceeds {daily_cap:.1f}h daily cap."})
                return True

            tsid = f"ts-{uuid.uuid4().hex[:6]}"
            conn.execute(
                """
                INSERT INTO timesheets (id, workspace_id, task_id, project_id, member_id, work_date, hours, billable, status, reviewer_note, notes, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?)
                """,
                (tsid, ws_id, task_id, project_id, member_id, work_date, hours, 1 if body.get("billable", True) else 0, status, notes, idem_key, now_iso),
            )
            # Drafts do NOT count toward task logged_hours (#19)
            if task_id:
                recompute_task_logged_hours(conn, task_id)
            label = str(notes or f"{hours}h entry")[:48]
            log_activity(conn, user["id"], f"logged {hours:.1f}h ({status}) on", "timesheet", label, project_id, ws_id)
            record_audit(conn, ws_id, user, "timesheet.create", f"logged {hours:.2f}h ({status})", "timesheet", tsid, after_obj={"hours": hours, "status": status, "work_date": work_date, "project_id": project_id}, ip_address=ip)
            conn.commit()
            ts_row = dict(conn.execute("SELECT * FROM timesheets WHERE id = ?", (tsid,)).fetchone())
            self._send_json(201, self._write_resp(conn, user, ws_id, {"id": tsid, "timesheet": ts_row}, project_id=project_id, include_ws=inc_ws))
            return True

        if path == "/api/discussions":
            did = f"d-{uuid.uuid4().hex[:6]}"
            project_id = str(body.get("project_id") or "")
            message = str(body.get("message") or "").strip()
            raw_eod_date = body.get("eod_date")
            eod_date = None
            if raw_eod_date is not None and str(raw_eod_date).strip():
                eod_date = _validate_iso_date(raw_eod_date)
                if not eod_date:
                    self._send_json(400, {"error": "A valid EOD date is required."})
                    return True
                if eod_date > today_str:
                    self._send_json(400, {"error": "EOD updates cannot be dated in the future."})
                    return True
            if not project_id or not message:
                self._send_json(400, {"error": "project_id and message are required"})
                return True
            if not can_view_all and project_id not in accessible_pids:
                self._send_json(403, {"error": "You can only post updates in your assigned project channels."})
                return True
            if not has_permission(conn, user, "task.comment", ws_id, project_id):
                self._send_json(403, {"error": "Permission 'task.comment' denied."})
                return True
            conn.execute(
                """
                INSERT INTO discussions (id, workspace_id, project_id, author_id, message, linked_task_id, created_at, eod_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (did, ws_id, project_id, user["id"], message, body.get("linked_task_id") or None, now_iso, eod_date),
            )
            mentioned_ids, _ = extract_mention_member_ids(conn, ws_id, project_id, message)
            for mid in mentioned_ids:
                if mid != user["id"]:
                    dispatch_notification(
                        conn, ws_id, mid, "mentioned",
                        f"{user['name']} mentioned you in project discussion",
                        message[:240], link_type="project", link_id=project_id, project_id=project_id, actor_id=user["id"],
                    )
            proj = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
            activity_action = f"posted EOD update ({eod_date}) in" if eod_date else "posted update in"
            log_activity(conn, user["id"], activity_action, "discussion", proj["name"] if proj else project_id, project_id, ws_id)
            conn.commit()
            disc_row = dict(conn.execute("SELECT * FROM discussions WHERE id = ?", (did,)).fetchone())
            self._send_json(201, self._write_resp(conn, user, ws_id, {"id": did, "discussion": disc_row}, project_id=project_id, include_ws=inc_ws))
            return True

        return False

    def _handle_post_calendars(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- Regional Calendars, Holidays & Leaves (#21) ----
        if path == "/api/calendars/regions":
            if not has_permission(conn, user, "capacity.manage", ws_id):
                self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                return True
            reg = str(body.get("region_code") or "").strip().upper()[:12]
            name = str(body.get("name") or "").strip()[:80]
            wdays = _normalize_work_days(body.get("work_days"))
            tz = str(body.get("timezone") or "UTC").strip()[:60]
            if not reg or not name or not wdays:
                self._send_json(400, {"error": "region_code, name, and work_days required."})
                return True
            cid = f"cal-{uuid.uuid4().hex[:6]}"
            conn.execute(
                "INSERT INTO regional_calendars (id, workspace_id, region_code, name, work_days, timezone, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (cid, ws_id, reg, name, wdays, tz, now_iso),
            )
            conn.commit()
            self._send_json(201, {"id": cid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path == "/api/calendars/holidays":
            if not has_permission(conn, user, "capacity.manage", ws_id):
                self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                return True
            hdate = _validate_iso_date(body.get("holiday_date"))
            name = str(body.get("name") or "").strip()[:80]
            reg = str(body.get("region_code") or "GLOBAL").strip().upper()[:12]
            if not hdate or not name:
                self._send_json(400, {"error": "Valid holiday_date and name required."})
                return True
            hid = f"hol-{uuid.uuid4().hex[:6]}"
            conn.execute(
                "INSERT INTO holidays (id, workspace_id, region_code, holiday_date, name, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (hid, ws_id, reg, hdate, name, now_iso),
            )
            conn.commit()
            self._send_json(201, {"id": hid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path == "/api/calendars/leaves":
            member_id = str(body.get("member_id") or user["id"]).strip()
            if member_id != user["id"] and not has_permission(conn, user, "capacity.manage", ws_id):
                self._send_json(403, {"error": "Permission 'capacity.manage' required to log leave for others."})
                return True
            sd = _validate_iso_date(body.get("start_date"))
            ed = _validate_iso_date(body.get("end_date"))
            if not sd or not ed or sd > ed:
                self._send_json(400, {"error": "Valid start_date and end_date required."})
                return True
            hrs = round(float(body.get("hours_per_day") or 8.0), 2)
            lid = f"lv-{uuid.uuid4().hex[:6]}"
            conn.execute(
                """
                INSERT INTO member_leaves (id, workspace_id, member_id, start_date, end_date, leave_type, hours_per_day, status, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (lid, ws_id, member_id, sd, ed, str(body.get("leave_type") or "PTO")[:40], hrs, str(body.get("status") or "approved")[:20], str(body.get("notes") or "")[:200], now_iso),
            )
            conn.commit()
            self._send_json(201, {"id": lid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path == "/api/capacity/allocations":
            if not has_permission(conn, user, "capacity.manage", ws_id):
                self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                return True
            member_id = str(body.get("member_id") or "").strip()
            project_id = str(body.get("project_id") or "").strip()
            start_d = _validate_iso_date(body.get("start_date"))
            end_d = _validate_iso_date(body.get("end_date"))
            work_days = _normalize_work_days(body.get("work_days"))
            daily_hours_value = body.get("daily_hours")
            try:
                daily_hours = round(float(daily_hours_value), 2) if daily_hours_value is not None else 0.0
            except (TypeError, ValueError):
                daily_hours = 0.0
            if not member_id or not project_id or not start_d or not end_d or start_d > end_d or not (0.25 <= daily_hours <= 16.0) or not work_days:
                self._send_json(400, {"error": "Valid member_id, project_id, dates, hours (0.25-16), and workdays required."})
                return True
            mem = conn.execute("SELECT id, name FROM team_members WHERE id = ?", (member_id,)).fetchone()
            proj = conn.execute("SELECT id, name, code FROM projects WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (project_id, ws_id)).fetchone()
            if not mem or not proj:
                self._send_json(404, {"error": "Selected employee or active project was not found in this workspace."})
                return True
            aid = f"ca-{uuid.uuid4().hex[:6]}"
            conn.execute(
                """
                INSERT INTO capacity_allocations
                (id, workspace_id, project_id, member_id, start_date, end_date, daily_hours, work_days, role_label, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, ws_id, project_id, member_id, start_d, end_d, daily_hours, work_days, str(body.get("role_label") or "")[:80], str(body.get("notes") or "")[:300], now_iso, now_iso),
            )
            conn.execute("INSERT OR IGNORE INTO project_members (project_id, member_id) VALUES (?, ?)", (project_id, member_id))
            log_activity(conn, user["id"], f"allocated {mem['name']} ({daily_hours:.1f}h/d) to", "capacity", f"{proj['code']} · {proj['name']}", project_id, ws_id)
            conn.commit()
            alloc_row = dict(conn.execute("SELECT * FROM capacity_allocations WHERE id = ?", (aid,)).fetchone())
            self._send_json(201, self._write_resp(conn, user, ws_id, {"id": aid, "allocation": alloc_row}, project_id=project_id, include_ws=inc_ws))
            return True

        return False

    def _handle_post_notifications(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if path == "/api/notifications/mark-read":
            nid = body.get("notification_id")
            if nid:
                conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND member_id = ? AND workspace_id = ?", (nid, user["id"], ws_id))
            else:
                conn.execute("UPDATE notifications SET is_read = 1 WHERE member_id = ? AND workspace_id = ?", (user["id"], ws_id))
            conn.commit()
            unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE workspace_id = ? AND member_id = ? AND is_read = 0", (ws_id, user["id"])).fetchone()[0]
            self._send_json(200, self._write_resp(conn, user, ws_id, {"ok": True, "unread": unread}, include_ws=inc_ws))
            return True

        if path == "/api/notifications/push-subscribe":
            endpoint = str(body.get("endpoint") or "browser://local").strip()[:400]
            keys = body.get("keys") or {}
            sid = f"psub-{uuid.uuid4().hex[:8]}"
            conn.execute("DELETE FROM push_subscriptions WHERE workspace_id = ? AND member_id = ? AND endpoint = ?", (ws_id, user["id"], endpoint))
            conn.execute(
                "INSERT INTO push_subscriptions (id, workspace_id, member_id, endpoint, p256dh, auth, user_agent, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (sid, ws_id, user["id"], endpoint, str(keys.get("p256dh") or ""), str(keys.get("auth") or ""), ua, now_iso),
            )
            conn.commit()
            self._send_json(201, {"id": sid, "ok": True})
            return True

        if path == "/api/notifications/test-push":
            notif = dispatch_notification(
                conn, ws_id, user["id"], "assigned",
                "Test Push & Email Notification",
                f"Web push and email delivery check triggered by {user['name']}.",
                link_type="workspace", link_id=ws_id, actor_id=user["id"],
                force_fail_email=bool(body.get("simulate_email_fail")),
            )
            conn.commit()
            deliveries = rows_to_dicts(
                conn.execute("SELECT id, channel, status, attempts, max_attempts, next_retry_at, last_error, sent_at, created_at FROM notification_deliveries WHERE workspace_id = ? AND member_id = ? ORDER BY created_at DESC LIMIT 20", (ws_id, user["id"])).fetchall()
            )
            self._send_json(201, self._write_resp(conn, user, ws_id, {"notification": notif, "deliveries": deliveries}, include_ws=inc_ws))
            return True

        if path == "/api/notifications/process-retries":
            stats = process_delivery_queue(conn, ws_id, force_due=bool(body.get("force", True)))
            conn.commit()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"stats": stats}, include_ws=inc_ws))
            return True

        if path == "/api/notifications/due-soon-sweep":
            created = run_due_soon_sweep(conn, ws_id, reference_date=body.get("reference_date"))
            conn.commit()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"created_count": len(created), "notifications": created}, include_ws=inc_ws))
            return True

        if path == "/api/mail/inbound":
            res, err, code = process_inbound_email(conn, ws_id, body)
            if err:
                self._send_json(code, {"error": err})
                return True
            conn.commit()
            if res is None:
                raise RuntimeError("Inbound mail processing returned no result without an error.")
            self._send_json(201, self._write_resp(conn, user, ws_id, res, include_ws=inc_ws))
            return True

        if path == "/api/mail/reports":
            if not has_permission(conn, user, "reports.send", ws_id):
                self._send_json(403, {"error": "Permission 'reports.send' required."})
                return True
            recipients = body.get("recipients") or [user["email"]]
            if isinstance(recipients, str):
                recipients = [r.strip() for r in recipients.split(",") if r.strip()]
            report = send_project_report_email(conn, ws_id, user, recipients, body.get("project_id"))
            log_activity(conn, user["id"], "emailed status report to", "report", f"{len(report['recipients'])} recipient(s)", body.get("project_id"), ws_id)
            record_audit(conn, ws_id, user, "export.email_report", "emailed project status report", "report", str(body.get("project_id") or "all"), after_obj={"recipients": [r["email"] for r in report["recipients"]]}, ip_address=ip)
            conn.commit()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"report": report}, include_ws=inc_ws))
            return True

        return False

    def _handle_post_automations(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], body: dict[str, Any], inc_ws: bool, now_iso: str, today_str: str, ip: str, ua: str, user: dict[str, Any], ws_id: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if path == "/api/automations":
            if not has_permission(conn, user, "automation.manage", ws_id):
                self._send_json(403, {"error": "Permission 'automation.manage' required."})
                return True
            name = str(body.get("name") or "").strip()[:120]
            ttype = str(body.get("trigger_type") or "").strip()
            atype = str(body.get("action_type") or "").strip()
            if not name or not ttype or not atype:
                self._send_json(400, {"error": "name, trigger_type, and action_type are required."})
                return True
            rid = f"auto-{uuid.uuid4().hex[:6]}"
            conn.execute(
                """
                INSERT INTO automation_rules (id, workspace_id, project_id, name, description, enabled, trigger_type, trigger_config_json, action_type, action_config_json, last_run_at, run_count, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?)
                """,
                (
                    rid, ws_id, body.get("project_id") or None, name, str(body.get("description") or "")[:240],
                    1 if body.get("enabled", True) else 0, ttype, json.dumps(body.get("trigger_config") or {}),
                    atype, json.dumps(body.get("action_config") or {}), user["id"], now_iso,
                ),
            )
            conn.commit()
            self._send_json(201, {"id": rid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path == "/api/automations/run-scheduled":
            runs = run_scheduled_automations(conn, ws_id, reference_date=body.get("reference_date"), actor_id=user["id"])
            conn.commit()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"runs": runs, "count": len(runs)}, include_ws=inc_ws))
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "integrations" and parts[3] == "test":
            provider = parts[2].lower()
            if not has_permission(conn, user, "integration.manage", ws_id):
                self._send_json(403, {"error": "Permission 'integration.manage' required."})
                return True
            res = send_chat_alerts(conn, ws_id, f"Axitex Test Alert ({provider.upper()})", f"Integration test triggered by {user['name']}.")
            self._send_json(200, {"ok": True, "results": res})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "git-links":
            tid = parts[2]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not has_permission(conn, user, "task.edit", ws_id, task["project_id"]):
                self._send_json(403, {"error": "Permission 'task.edit' required."})
                return True
            link = link_git_item(
                conn, ws_id, tid,
                str(body.get("provider") or "github").lower(),
                str(body.get("link_type") or "pr").lower(),
                str(body.get("repo") or "axitex/repo"),
                str(body.get("ref_id") or "#1"),
                str(body.get("title") or "Linked PR/Commit"),
                str(body.get("url") or ""),
                str(body.get("status") or "open"),
                str(body.get("author") or user["login_id"]),
            )
            conn.commit()
            self._send_json(201, {"git_link": link, "details": self._build_task_details(conn, ws_id, task)})
            return True

        if len(parts) == 4 and parts[0] == "api" and parts[1] == "tasks" and parts[3] == "external-links":
            tid = parts[2]
            task = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (tid, ws_id)).fetchone()
            if not task:
                self._send_json(404, {"error": "Task not found."})
                return True
            if not has_permission(conn, user, "task.edit", ws_id, task["project_id"]):
                self._send_json(403, {"error": "Permission 'task.edit' required."})
                return True
            title = str(body.get("title") or "").strip()[:160]
            url = str(body.get("url") or "").strip()[:500]
            if not title or not url:
                self._send_json(400, {"error": "title and url are required."})
                return True
            eid = f"ext-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO task_external_links (id, workspace_id, task_id, provider, link_type, title, url, event_start, event_end, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eid, ws_id, tid, str(body.get("provider") or "google").lower(),
                    str(body.get("link_type") or "drive").lower(), title, url,
                    body.get("event_start") or None, body.get("event_end") or None, user["id"], now_iso,
                ),
            )
            conn.commit()
            self._send_json(201, {"id": eid, "details": self._build_task_details(conn, ws_id, task)})
            return True

        if path == "/api/tokens":
            if not has_permission(conn, user, "integration.manage", ws_id):
                self._send_json(403, {"error": "Permission 'integration.manage' required."})
                return True
            name = str(body.get("name") or "External Integration Token").strip()
            scopes = body.get("scopes") or ["read", "write"]
            tok_row, raw_token = create_api_token(conn, ws_id, name, scopes, user["id"])
            record_audit(conn, ws_id, user, "integration.token_create", f"created API token '{name}'", "api_token", tok_row["id"], after_obj={"scopes": scopes}, ip_address=ip)
            conn.commit()
            self._send_json(201, {"token": tok_row, "raw_token": raw_token, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if path in ("/api/webhooks", "/api/v1/webhooks"):
            if not has_permission(conn, user, "integration.manage", ws_id):
                self._send_json(403, {"error": "Permission 'integration.manage' required."})
                return True
            name = str(body.get("name") or "").strip()[:80]
            url = str(body.get("url") or "").strip()[:400]
            if not name or not url:
                self._send_json(400, {"error": "Webhook name and url are required."})
                return True
            wh_id = f"wh-{uuid.uuid4().hex[:6]}"
            wh_secret = str(body.get("secret") or f"whsec_{secrets.token_urlsafe(16)}")
            events = body.get("events") or ["task.created", "task.updated", "comment.created"]
            conn.execute(
                """
                INSERT INTO webhooks (id, workspace_id, name, url, secret, events_json, enabled, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (wh_id, ws_id, name, url, wh_secret, json.dumps(events), user["id"], now_iso),
            )
            conn.commit()
            self._send_json(201, {"id": wh_id, "secret": wh_secret, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        return False

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        conn = get_conn()
        try:
            if parsed.path.startswith("/api/audit-logs"):
                self._send_json(405, {"error": "Audit log is immutable."})
                return
            user = authenticate_headers(conn, self.headers)
            if not user:
                self._send_json(401, {"error": "Authentication required."})
                return
            ws_id = user["workspace_id"]
            body = self._read_json()
            now_iso = _utc_now_iso()
            ip = self._client_ip()

            if len(parts) == 5 and parts[0] == "api" and parts[1] == "admin" and parts[2] == "users" and parts[4] == "projects":
                if not has_permission(conn, user, "project.manage_members", ws_id):
                    self._send_json(403, {"error": "Permission 'project.manage_members' required."})
                    return
                target_id = parts[3]
                target = conn.execute("SELECT id, name FROM team_members WHERE id = ?", (target_id,)).fetchone()
                if not target:
                    self._send_json(404, {"error": "Team member not found."})
                    return
                project_ids = body.get("project_ids")
                if not isinstance(project_ids, list):
                    self._send_json(400, {"error": "project_ids array is required."})
                    return
                before_pids = [r["project_id"] for r in conn.execute("SELECT pm.project_id FROM project_members pm JOIN projects p ON p.id = pm.project_id WHERE pm.member_id = ? AND p.workspace_id = ?", (target_id, ws_id)).fetchall()]
                project_roles = body.get("project_roles") or {}
                conn.execute(
                    "DELETE FROM project_members WHERE member_id = ? AND project_id IN (SELECT id FROM projects WHERE workspace_id = ?)",
                    (target_id, ws_id),
                )
                for pid in project_ids:
                    if conn.execute("SELECT 1 FROM projects WHERE id = ? AND workspace_id = ?", (pid, ws_id)).fetchone():
                        prole = project_roles.get(pid)
                        norm_prole = normalize_role_id(prole) if prole else None
                        conn.execute(
                            "INSERT OR IGNORE INTO project_members (project_id, member_id, project_role) VALUES (?, ?, ?)",
                            (pid, target_id, norm_prole),
                        )
                record_audit(conn, ws_id, user, "admin.project_access", f"updated project access for {target['name']}", "user", target_id, before_obj={"project_ids": before_pids}, after_obj={"project_ids": project_ids, "project_roles": project_roles}, ip_address=ip)
                log_activity(conn, user["id"], "updated project access for", "user", target["name"], None, ws_id)
                conn.commit()
                self._send_json(200, {"ok": True, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 5 and parts[0] == "api" and parts[1] == "admin" and parts[2] == "users" and parts[4] == "role":
                if not has_permission(conn, user, "admin.manage_roles", ws_id):
                    self._send_json(403, {"error": "Permission 'admin.manage_roles' required."})
                    return
                target_id = parts[3]
                role_id = normalize_role_id(body.get("role_id"))
                if role_id not in VALID_ROLE_IDS:
                    self._send_json(400, {"error": "Invalid role_id."})
                    return
                prev_row = conn.execute("SELECT role_id FROM workspace_members WHERE workspace_id = ? AND member_id = ?", (ws_id, target_id)).fetchone()
                prev_role = prev_row["role_id"] if prev_row else None
                conn.execute(
                    """
                    INSERT INTO workspace_members (workspace_id, member_id, role_id, is_default, joined_at)
                    VALUES (?, ?, ?, 0, ?)
                    ON CONFLICT(workspace_id, member_id) DO UPDATE SET role_id = excluded.role_id
                    """,
                    (ws_id, target_id, role_id, now_iso),
                )
                conn.execute("UPDATE team_members SET role_type = ? WHERE id = ?", ("admin" if role_id == "admin" else "employee", target_id))
                record_audit(conn, ws_id, user, "admin.role_change", f"changed workspace role to {role_id}", "user", target_id, before_obj={"role_id": prev_role}, after_obj={"role_id": role_id}, ip_address=ip)
                log_activity(conn, user["id"], f"assigned role '{role_id}' to", "user", target_id, None, ws_id)
                conn.commit()
                self._send_json(200, {"ok": True, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if parsed.path == "/api/admin/permissions":
                if not has_permission(conn, user, "admin.manage_roles", ws_id):
                    self._send_json(403, {"error": "Permission 'admin.manage_roles' required."})
                    return
                matrix = body.get("matrix")
                if not isinstance(matrix, dict):
                    self._send_json(400, {"error": "matrix object is required."})
                    return
                before_matrix = get_permission_matrix(conn, ws_id)
                for rid, perms in matrix.items():
                    if rid not in VALID_ROLE_IDS or not isinstance(perms, dict):
                        continue
                    for pkey, allowed in perms.items():
                        if pkey not in ALL_PERMISSION_KEYS:
                            continue
                        val = 1 if (rid == "admin" and pkey == "admin.manage_roles") else (1 if allowed else 0)
                        conn.execute(
                            """
                            INSERT INTO role_permissions (workspace_id, role_id, permission_key, allowed)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(workspace_id, role_id, permission_key) DO UPDATE SET allowed = excluded.allowed
                            """,
                            (ws_id, rid, pkey, val),
                        )
                after_matrix = get_permission_matrix(conn, ws_id)
                record_audit(conn, ws_id, user, "admin.permission_matrix", "updated RBAC permission matrix", "role_permissions", ws_id, before_obj=before_matrix, after_obj=after_matrix, ip_address=ip)
                log_activity(conn, user["id"], "updated RBAC permission matrix", "system", "Role Permissions", None, ws_id)
                conn.commit()
                self._send_json(200, {"matrix": after_matrix, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if parsed.path == "/api/admin/retention":
                if not has_permission(conn, user, "workspace.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'workspace.manage' required."})
                    return
                pol = upsert_retention_policy(
                    conn, ws_id, user,
                    int(body.get("audit_days", 365)),
                    int(body.get("archive_days", 180)),
                    int(body.get("attachment_days", 365)),
                    int(body.get("notification_days", 90)),
                )
                conn.commit()
                self._send_json(200, {"policy": pol, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if parsed.path == "/api/notifications/preferences":
                prefs = update_user_preferences(
                    conn, ws_id, user["id"],
                    preferences=body.get("preferences"),
                    unsubscribed_all=body.get("unsubscribed_all"),
                )
                conn.commit()
                self._send_json(200, {"preferences": prefs, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "workflow":
                pid = parts[2]
                if not conn.execute("SELECT 1 FROM projects WHERE id = ? AND workspace_id = ?", (pid, ws_id)).fetchone():
                    self._send_json(404, {"error": "Project not found."})
                    return
                if not has_permission(conn, user, "workflow.manage", ws_id, pid):
                    self._send_json(403, {"error": "Permission 'workflow.manage' required."})
                    return
                prev_wf = get_project_workflow(conn, pid, ws_id)
                wf = upsert_project_workflow(conn, ws_id, pid, body.get("statuses") or [], body.get("transitions") or {}, body.get("required_fields") or {})
                record_audit(conn, ws_id, user, "workflow.update", f"updated workflow for project {pid}", "project_workflow", pid, before_obj=prev_wf, after_obj=wf, ip_address=ip)
                conn.commit()
                self._send_json(200, {"workflow": wf, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "integrations":
                if not has_permission(conn, user, "integration.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'integration.manage' required."})
                    return
                provider = parts[2].lower()
                cfg = upsert_integration_config(conn, ws_id, provider, str(body.get("name") or provider.title()), body.get("config") or {}, bool(body.get("enabled", True)))
                conn.commit()
                self._send_json(200, {"integration": cfg, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            self._send_json(404, {"error": f"Unknown endpoint: {parsed.path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
        finally:
            conn.close()

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        parts = [p for p in parsed.path.split("/") if p]
        qs = parse_qs(parsed.query)
        conn = get_conn()
        try:
            if parsed.path.startswith("/api/audit-logs"):
                self._send_json(405, {"error": "Audit log is immutable."})
                return
            user = authenticate_headers(conn, self.headers)
            if not user:
                self._send_json(401, {"error": "Authentication required."})
                return
            ws_id = user["workspace_id"]
            if not self._require_token_scope(user, "write"):
                self._send_json(403, {"error": "API token lacks 'write' scope."})
                return
            accessible_pids = get_accessible_project_ids(conn, user, ws_id)
            can_view_all = has_permission(conn, user, "project.view_all", ws_id)
            body = self._read_json()
            inc_ws = bool(body.get("include_workspace")) or qs.get("include_workspace", ["0"])[0] == "1"
            now_iso = _utc_now_iso()
            ip = self._client_ip()

            if self._handle_patch_workspace(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_user_status(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_project(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_task(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_checklist(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_comment(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_timesheet(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_capacity(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            if self._handle_patch_automation_team(conn, path, parts, qs, user, ws_id, body, inc_ws, now_iso, ip, accessible_pids, can_view_all):
                return
            self._send_json(404, {"error": f"Unknown endpoint: {parsed.path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
        finally:
            conn.close()

    def _handle_patch_workspace(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if path == "/api/workspaces/current":
            if not has_permission(conn, user, "workspace.manage", ws_id):
                self._send_json(403, {"error": "Permission 'workspace.manage' required."})
                return True
            prev_ws = dict(conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone())
            updates, vals = [], []
            for f in ("name", "client_name", "brand_color", "mail_domain"):
                if f in body:
                    updates.append(f"{f} = ?")
                    vals.append(str(body[f]).strip()[:100])
            if "settings" in body and isinstance(body["settings"], dict):
                updates.append("settings_json = ?")
                vals.append(json.dumps(body["settings"]))
            if updates:
                vals.append(ws_id)
                conn.execute(f"UPDATE workspaces SET {', '.join(updates)} WHERE id = ?", vals)
                nxt_ws = dict(conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone())
                record_audit(conn, ws_id, user, "workspace.update", "updated workspace settings", "workspace", ws_id, before_obj=prev_ws, after_obj=nxt_ws, ip_address=ip)
            conn.commit()
            self._send_json(200, {"workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        return False

    def _handle_patch_user_status(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- User Deactivate / Reactivate (#18) ----
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "admin" and parts[2] == "users" and parts[4] == "status":
            if not has_permission(conn, user, "admin.manage_users", ws_id):
                self._send_json(403, {"error": "Permission 'admin.manage_users' required."})
                return True
            target_id = parts[3]
            if target_id == user["id"] and not body.get("is_active", True):
                self._send_json(400, {"error": "You cannot deactivate your own active session."})
                return True
            target = conn.execute("SELECT id, login_id, is_active FROM team_members WHERE id = ?", (target_id,)).fetchone()
            if not target:
                self._send_json(404, {"error": "User not found."})
                return True
            new_active = 1 if body.get("is_active", True) else 0
            conn.execute("UPDATE team_members SET is_active = ? WHERE id = ?", (new_active, target_id))
            if new_active == 0:
                conn.execute("DELETE FROM sessions WHERE member_id = ?", (target_id,))
            ev_type = "admin.user_reactivate" if new_active else "admin.user_deactivate"
            record_audit(conn, ws_id, user, ev_type, f"{'reactivated' if new_active else 'deactivated'} user {target['login_id']}", "user", target_id, before_obj={"is_active": bool(target["is_active"])}, after_obj={"is_active": bool(new_active)}, ip_address=ip)
            conn.commit()
            self._send_json(200, {"ok": True, "is_active": bool(new_active), "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        return False

    def _handle_patch_project(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "projects":
            pid = parts[2]
            existing = conn.execute("SELECT * FROM projects WHERE id = ? AND workspace_id = ?", (pid, ws_id)).fetchone()
            if not existing:
                self._send_json(404, {"error": "Project not found."})
                return True
            if not has_permission(conn, user, "project.edit", ws_id, pid):
                self._send_json(403, {"error": "Permission 'project.edit' required."})
                return True
            updates, vals = [], []
            before_d, after_d = {}, {}
            for f in ("name", "client", "status", "color", "start_date", "end_date", "budget_hours", "financial_budget", "currency_code", "description", "lead_id", "approver_id"):
                if f in body:
                    before_d[f] = existing[f]
                    after_d[f] = body[f]
                    updates.append(f"{f} = ?")
                    vals.append(body[f])
            if updates:
                vals.append(pid)
                conn.execute(f"UPDATE projects SET {', '.join(updates)} WHERE id = ?", vals)
                record_audit(conn, ws_id, user, "project.update", f"updated project {existing['code']}", "project", pid, before_obj=before_d, after_obj=after_d, ip_address=ip)
            conn.commit()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"id": pid}, project_id=pid, include_ws=inc_ws))
            return True

        return False

    def _handle_patch_task(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        # ---- Task Update with Lifecycle Rules, No Silent Progress Overwrite & Audit Before/After (#20) ----
        if (len(parts) == 3 and parts[0] == "api" and parts[1] == "tasks") or (
            len(parts) == 4 and parts[0] == "api" and parts[1] == "v1" and parts[2] == "tasks"
        ):
            tid = parts[2] if parts[1] == "tasks" else parts[3]
            existing = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ? AND archived_at IS NULL", (tid, ws_id)).fetchone()
            if not existing:
                self._send_json(404, {"error": "Task not found"})
                return True
            if not can_view_all and existing["project_id"] not in accessible_pids:
                self._send_json(403, {"error": "You do not have access to modify this task."})
                return True
            if not has_permission(conn, user, "task.edit", ws_id, existing["project_id"]):
                self._send_json(403, {"error": "Permission 'task.edit' denied."})
                return True
            target_pid = str(body.get("project_id") or existing["project_id"])
            if not can_view_all and target_pid not in accessible_pids:
                self._send_json(403, {"error": "Cannot move task to an unassigned project."})
                return True

            # Lifecycle rule 1: Reassign
            if "assignee_id" in body and body["assignee_id"] != existing["assignee_id"]:
                can_reassign = has_permission(conn, user, "task.reassign", ws_id, target_pid)
                is_self_claim = (not existing["assignee_id"] and body["assignee_id"] == user["id"])
                if not can_reassign and not is_self_claim:
                    self._send_json(403, {"error": "Permission 'task.reassign' required to reassign tasks."})
                    return True

            # Lifecycle rule 2: Complete or Reopen
            target_status = str(body.get("status") or existing["status"])
            if target_status != existing["status"]:
                if existing["status"] == "completed":
                    if not has_permission(conn, user, "task.reopen", ws_id, target_pid):
                        self._send_json(403, {"error": "Permission 'task.reopen' required to reopen a completed task."})
                        return True
                if target_status == "completed":
                    is_owner = existing["assignee_id"] == user["id"] or existing["reviewer_id"] == user["id"]
                    if not has_permission(conn, user, "task.complete", ws_id, target_pid) and not is_owner:
                        self._send_json(403, {"error": "Permission 'task.complete' required to complete this task."})
                        return True

            # Lifecycle rule 3: Reschedule
            if ("start_date" in body and body["start_date"] != existing["start_date"]) or ("due_date" in body and body["due_date"] != existing["due_date"]):
                is_owner = existing["assignee_id"] == user["id"]
                if not has_permission(conn, user, "task.reschedule", ws_id, target_pid) and not is_owner:
                    self._send_json(403, {"error": "Permission 'task.reschedule' required to reschedule tasks."})
                    return True
                ns = str(body.get("start_date", existing["start_date"]))
                nd = str(body.get("due_date", existing["due_date"]))
                if ns > nd:
                    self._send_json(400, {"error": "start_date cannot be later than due_date."})
                    return True

            custom_vals, cf_err = validate_custom_values(
                conn, target_pid, body.get("custom_values"), existing_values_json=existing["custom_values_json"]
            )
            if cf_err:
                self._send_json(400, {"error": cf_err})
                return True

            candidate = {
                "description": body.get("description", existing["description"]),
                "assignee_id": body.get("assignee_id", existing["assignee_id"]),
                "reviewer_id": body.get("reviewer_id", existing["reviewer_id"]),
                "due_date": body.get("due_date", existing["due_date"]),
                "start_date": body.get("start_date", existing["start_date"]),
                "estimated_hours": body.get("estimated_hours", existing["estimated_hours"]),
                "is_milestone": body.get("is_milestone", existing["is_milestone"]),
                "priority": body.get("priority", existing["priority"]),
                "tags": body.get("tags", existing["tags"]),
            }
            if "status" in body and target_status != existing["status"]:
                wf_err = validate_workflow_transition_and_requirements(
                    conn, target_pid, existing["status"], target_status, candidate, custom_vals
                )
                if wf_err:
                    self._send_json(400, {"error": wf_err})
                    return True

            if "parent_task_id" in body and body["parent_task_id"] == tid:
                self._send_json(400, {"error": "Task cannot be its own parent."})
                return True

            allowed = [
                "project_id", "parent_task_id", "title", "description", "status", "priority",
                "assignee_id", "reviewer_id", "start_date", "due_date", "progress",
                "estimated_hours", "is_milestone", "depends_on",
                "position", "tags", "recurrence_rule",
            ]
            updates, values = [], []
            before_diff, after_diff = {}, {}
            for field in allowed:
                if field in body:
                    val = 1 if (field == "is_milestone" and body[field]) else (0 if field == "is_milestone" else body[field])
                    if field == "progress":
                        val = max(0, min(100, int(val)))
                    if existing[field] != val:
                        before_diff[field] = existing[field]
                        after_diff[field] = val
                    updates.append(f"{field} = ?")
                    values.append(val)
            if "custom_values" in body:
                new_cf_json = json.dumps(custom_vals)
                if new_cf_json != existing["custom_values_json"]:
                    before_diff["custom_values"] = existing["custom_values_json"]
                    after_diff["custom_values"] = new_cf_json
                updates.append("custom_values_json = ?")
                values.append(new_cf_json)

            # NOTE (#20): NO silent progress overwrite (35/85/0) when status changes!

            if updates:
                updates.append("updated_at = ?")
                values.extend([now_iso, tid])
                conn.execute(f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?", values)

                if existing["parent_task_id"]:
                    recompute_task_rollup(conn, existing["parent_task_id"])

                if before_diff or after_diff:
                    record_audit(conn, ws_id, user, "task.update", f"updated task '{existing['title']}'", "task", tid, before_obj=before_diff, after_obj=after_diff, ip_address=ip)

                if "assignee_id" in body and body["assignee_id"] and body["assignee_id"] != existing["assignee_id"] and body["assignee_id"] != user["id"]:
                    dispatch_notification(
                        conn, ws_id, body["assignee_id"], "assigned",
                        f"Reassigned: {body.get('title') or existing['title']}",
                        f"{user['name']} assigned '{existing['title']}' to you.",
                        link_type="task", link_id=tid, project_id=target_pid, actor_id=user["id"],
                    )

                if "status" in body and target_status != existing["status"]:
                    log_activity(conn, user["id"], f"moved to {target_status}", "task", body.get("title") or existing["title"], target_pid, ws_id)
                    fire_automations_for_event(
                        conn, ws_id, "status_changed", tid,
                        context={"from_status": existing["status"], "to_status": target_status},
                        actor_id=user["id"],
                    )
                    send_chat_alerts(conn, ws_id, f"Task Moved: {existing['title']}", f"{existing['status']} -> {target_status}")
                elif "start_date" in body or "due_date" in body:
                    log_activity(conn, user["id"], "rescheduled on Gantt", "task", existing["title"], target_pid, ws_id)

                emit_webhook_event(conn, ws_id, "task.updated", {"task_id": tid, "project_id": target_pid, "status": target_status})

            conn.commit()
            updated_task = enrich_task_dict(conn, conn.execute("SELECT * FROM tasks WHERE id = ?", (tid,)).fetchone())
            self._send_json(200, self._write_resp(conn, user, ws_id, {"id": tid, "task": updated_task}, project_id=target_pid, include_ws=inc_ws))
            return True

        return False

    def _handle_patch_checklist(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "checklist":
            cid = parts[2]
            item = conn.execute("SELECT * FROM task_checklist_items WHERE id = ? AND workspace_id = ?", (cid, ws_id)).fetchone()
            if not item:
                self._send_json(404, {"error": "Checklist item not found."})
                return True
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (item["task_id"],)).fetchone()
            if not task:
                self._send_json(404, {"error": "Parent task not found."})
                return True
            if not has_permission(conn, user, "task.edit", ws_id, task["project_id"]):
                self._send_json(403, {"error": "Permission 'task.edit' denied."})
                return True
            updates, values = [], []
            for f in ("title", "assignee_id", "due_date", "position", "effort_weight"):
                if f in body:
                    updates.append(f"{f} = ?")
                    values.append(body[f] if body[f] != "" else None)
            if "is_done" in body:
                updates.append("is_done = ?")
                values.append(1 if body["is_done"] else 0)
            if updates:
                updates.append("updated_at = ?")
                values.extend([now_iso, cid])
                conn.execute(f"UPDATE task_checklist_items SET {', '.join(updates)} WHERE id = ?", values)
                recompute_task_rollup(conn, task["id"])

                if "assignee_id" in body and body["assignee_id"] and body["assignee_id"] != item["assignee_id"] and body["assignee_id"] != user["id"]:
                    dispatch_notification(
                        conn, ws_id, body["assignee_id"], "assigned",
                        f"Checklist assigned: {body.get('title') or item['title']}",
                        f"{user['name']} assigned checklist item '{item['title']}' on '{task['title']}'.",
                        link_type="task", link_id=task["id"], project_id=task["project_id"], actor_id=user["id"],
                    )

                all_chk = conn.execute("SELECT is_done FROM task_checklist_items WHERE task_id = ?", (task["id"],)).fetchall()
                if all_chk and all(r["is_done"] for r in all_chk):
                    fire_automations_for_event(conn, ws_id, "checklist_completed", task["id"], actor_id=user["id"])

            conn.commit()
            updated_task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"id": cid, "details": self._build_task_details(conn, ws_id, updated_task)}, project_id=task["project_id"], include_ws=inc_ws))
            return True

        return False

    def _handle_patch_comment(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "comments":
            cid = parts[2]
            cmt = conn.execute("SELECT * FROM task_comments WHERE id = ? AND workspace_id = ? AND deleted_at IS NULL", (cid, ws_id)).fetchone()
            if not cmt:
                self._send_json(404, {"error": "Comment not found."})
                return True
            if cmt["author_id"] != user["id"]:
                self._send_json(403, {"error": "Only the comment author can edit this comment."})
                return True
            new_body = str(body.get("body") or "").strip()
            if not new_body:
                self._send_json(400, {"error": "Comment body cannot be empty."})
                return True
            mentions, ignored = extract_mention_member_ids(conn, ws_id, cmt["project_id"], new_body)
            conn.execute(
                "UPDATE task_comments SET body = ?, mentions_json = ?, edited_at = ? WHERE id = ?",
                (new_body[:2000], json.dumps(mentions), now_iso, cid),
            )
            conn.commit()
            task = conn.execute("SELECT * FROM tasks WHERE id = ?", (cmt["task_id"],)).fetchone()
            self._send_json(200, self._write_resp(conn, user, ws_id, {"id": cid, "ignored_mentions": ignored, "details": self._build_task_details(conn, ws_id, task)}, project_id=cmt["project_id"], include_ws=inc_ws))
            return True

        return False

    def _handle_patch_timesheet(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "timesheets":
            tsid = parts[2]
            existing = conn.execute("SELECT * FROM timesheets WHERE id = ? AND workspace_id = ?", (tsid, ws_id)).fetchone()
            if not existing:
                self._send_json(404, {"error": "Timesheet entry not found"})
                return True
            lock_err = self._check_period_locked(conn, ws_id, str(body.get("work_date") or existing["work_date"]))
            if lock_err:
                self._send_json(409, {"error": lock_err})
                return True
            can_approve = self._can_approve_project_timesheets(conn, user, ws_id, existing["project_id"])
            if not can_approve and existing["member_id"] != user["id"]:
                self._send_json(403, {"error": "You can only update your own timesheet entries."})
                return True
            if not can_approve and body.get("status") in ("approved", "returned"):
                self._send_json(403, {"error": "Permission 'timesheet.approve' or project approver role required."})
                return True
            if "hours" in body or "work_date" in body:
                wd_check = str(body.get("work_date") or existing["work_date"])
                hours_value = body.get("hours") if "hours" in body else existing["hours"]
                if hours_value is None:
                    self._send_json(400, {"error": "Hours must be positive."})
                    return True
                new_h = round(float(hours_value), 2)
                if new_h <= 0:
                    self._send_json(400, {"error": "Hours must be positive."})
                    return True
                daily_cap = self._get_daily_ts_cap(conn, ws_id)
                other_h = conn.execute(
                    "SELECT COALESCE(SUM(hours), 0) FROM timesheets WHERE workspace_id = ? AND member_id = ? AND work_date = ? AND id != ? AND status != 'returned'",
                    (ws_id, existing["member_id"], wd_check, tsid),
                ).fetchone()[0]
                if round(float(other_h) + new_h, 2) > daily_cap:
                    self._send_json(400, {"error": f"Daily hour cap ({daily_cap:.1f}h) exceeded on {wd_check}."})
                    return True

            allowed = ["hours", "billable", "status", "notes", "work_date", "reviewer_note"]
            updates, values = [], []
            before_d, after_d = {}, {}
            for field in allowed:
                if field in body:
                    val = (1 if body[field] else 0) if field == "billable" else body[field]
                    if existing[field] != val:
                        before_d[field] = existing[field]
                        after_d[field] = val
                    updates.append(f"{field} = ?")
                    values.append(val)
            if updates:
                values.append(tsid)
                conn.execute(f"UPDATE timesheets SET {', '.join(updates)} WHERE id = ?", values)
                if existing["task_id"]:
                    recompute_task_logged_hours(conn, existing["task_id"])
                new_st = body.get("status")
                if new_st in ("approved", "returned") and new_st != existing["status"]:
                    ev = "timesheet_approved" if new_st == "approved" else "timesheet_returned"
                    rnote = str(body.get("reviewer_note") or "").strip()
                    msg_body = f"Your {existing['hours']}h timesheet ({existing['work_date']}) was {new_st} by {user['name']}."
                    if rnote:
                        msg_body += f" Note: {rnote}"
                    dispatch_notification(
                        conn, ws_id, existing["member_id"], ev,
                        f"Timesheet {new_st}: {existing['hours']}h",
                        msg_body, link_type="timesheet", link_id=tsid, project_id=existing["project_id"], actor_id=user["id"],
                    )
                    emit_webhook_event(conn, ws_id, f"timesheet.{new_st}", {"timesheet_id": tsid, "member_id": existing["member_id"]})
                record_audit(conn, ws_id, user, f"timesheet.{new_st or 'update'}", f"updated timesheet {tsid}", "timesheet", tsid, before_obj=before_d, after_obj=after_d, ip_address=ip)
            conn.commit()
            ts_row = dict(conn.execute("SELECT * FROM timesheets WHERE id = ?", (tsid,)).fetchone())
            self._send_json(200, self._write_resp(conn, user, ws_id, {"id": tsid, "timesheet": ts_row}, project_id=existing["project_id"], include_ws=inc_ws))
            return True

        return False

    def _handle_patch_capacity(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "capacity" and parts[2] == "allocations":
            if not has_permission(conn, user, "capacity.manage", ws_id):
                self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                return True
            aid = parts[3]
            existing = conn.execute("SELECT * FROM capacity_allocations WHERE id = ? AND workspace_id = ?", (aid, ws_id)).fetchone()
            if not existing:
                self._send_json(404, {"error": "Capacity allocation not found."})
                return True
            member_id = str(body.get("member_id") or existing["member_id"]).strip()
            project_id = str(body.get("project_id") or existing["project_id"]).strip()
            start_d = _validate_iso_date(body.get("start_date") if "start_date" in body else existing["start_date"])
            end_d = _validate_iso_date(body.get("end_date") if "end_date" in body else existing["end_date"])
            work_days = _normalize_work_days(body.get("work_days") if "work_days" in body else existing["work_days"])
            daily_hours = round(float(body["daily_hours"] if "daily_hours" in body else existing["daily_hours"]), 2)
            if not start_d or not end_d or start_d > end_d or not (0.25 <= daily_hours <= 16.0) or not work_days:
                self._send_json(400, {"error": "Invalid allocation dates, hours, or workdays."})
                return True
            mem = conn.execute("SELECT id, name FROM team_members WHERE id = ?", (member_id,)).fetchone()
            proj = conn.execute("SELECT id, name, code FROM projects WHERE id = ? AND workspace_id = ?", (project_id, ws_id)).fetchone()
            if not mem or not proj:
                self._send_json(404, {"error": "Employee or project not found."})
                return True
            conn.execute(
                """
                UPDATE capacity_allocations
                SET project_id = ?, member_id = ?, start_date = ?, end_date = ?, daily_hours = ?,
                    work_days = ?, role_label = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (project_id, member_id, start_d, end_d, daily_hours, work_days, str(body.get("role_label", existing["role_label"]))[:80], str(body.get("notes", existing["notes"]))[:300], now_iso, aid),
            )
            conn.commit()
            alloc_row = dict(conn.execute("SELECT * FROM capacity_allocations WHERE id = ?", (aid,)).fetchone())
            self._send_json(200, self._write_resp(conn, user, ws_id, {"id": aid, "allocation": alloc_row}, project_id=project_id, include_ws=inc_ws))
            return True

        return False

    def _handle_patch_automation_team(self, conn: sqlite3.Connection, path: str, parts: list[str], qs: dict[str, list[str]], user: dict[str, Any], ws_id: str, body: dict[str, Any], inc_ws: bool, now_iso: str, ip: str, accessible_pids: set[str], can_view_all: bool) -> bool:
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "automations":
            if not has_permission(conn, user, "automation.manage", ws_id):
                self._send_json(403, {"error": "Permission 'automation.manage' required."})
                return True
            rid = parts[2]
            updates, vals = [], []
            if "enabled" in body:
                updates.append("enabled = ?")
                vals.append(1 if body["enabled"] else 0)
            if "name" in body:
                updates.append("name = ?")
                vals.append(str(body["name"])[:120])
            if updates:
                vals.extend([rid, ws_id])
                conn.execute(f"UPDATE automation_rules SET {', '.join(updates)} WHERE id = ? AND workspace_id = ?", vals)
            conn.commit()
            self._send_json(200, {"ok": True, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        if len(parts) == 3 and parts[0] == "api" and parts[1] == "team":
            mid = parts[2]
            is_adm_user = has_permission(conn, user, "admin.manage_users", ws_id)
            if not is_adm_user and mid != user["id"]:
                self._send_json(403, {"error": "You can only update your own availability status."})
                return True
            if "availability" in body:
                conn.execute("UPDATE team_members SET availability = ? WHERE id = ?", (str(body["availability"])[:40], mid))
            if "capacity_hours" in body:
                if not has_permission(conn, user, "capacity.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                    return True
                cap_h = round(float(body["capacity_hours"]), 1)
                if not (5.0 <= cap_h <= 80.0):
                    self._send_json(400, {"error": "Weekly capacity_hours must be between 5 and 80."})
                    return True
                conn.execute("UPDATE team_members SET capacity_hours = ? WHERE id = ?", (cap_h, mid))
            if "region_code" in body:
                conn.execute("UPDATE team_members SET region_code = ? WHERE id = ?", (str(body["region_code"]).upper()[:12], mid))
            conn.commit()
            self._send_json(200, {"id": mid, "workspace": compute_workspace_payload(conn, user, ws_id)})
            return True

        return False

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        qs = parse_qs(parsed.query)
        conn = get_conn()
        try:
            if parsed.path.startswith("/api/audit-logs"):
                self._send_json(405, {"error": "Audit log entries cannot be deleted."})
                return
            user = authenticate_headers(conn, self.headers)
            if not user:
                self._send_json(401, {"error": "Authentication required."})
                return
            ws_id = user["workspace_id"]
            if not self._require_token_scope(user, "write"):
                self._send_json(403, {"error": "API token lacks 'write' scope."})
                return
            inc_ws = qs.get("include_workspace", ["0"])[0] == "1"
            now_iso = _utc_now_iso()
            ip = self._client_ip()

            # Archive project instead of cascade delete (#14)
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "projects":
                pid = parts[2]
                existing = conn.execute("SELECT * FROM projects WHERE id = ? AND workspace_id = ?", (pid, ws_id)).fetchone()
                if not existing:
                    self._send_json(404, {"error": "Project not found."})
                    return
                if not has_permission(conn, user, "project.edit", ws_id, pid):
                    self._send_json(403, {"error": "Permission 'project.edit' required to archive projects."})
                    return
                conn.execute("UPDATE projects SET archived_at = ?, archived_by = ? WHERE id = ?", (now_iso, user["id"], pid))
                conn.execute("UPDATE tasks SET archived_at = ?, archived_by = ? WHERE project_id = ? AND archived_at IS NULL", (now_iso, user["id"], pid))
                record_audit(conn, ws_id, user, "project.archive", f"archived project {existing['code']} (timesheets preserved)", "project", pid, before_obj={"archived_at": None}, after_obj={"archived_at": now_iso}, ip_address=ip)
                conn.commit()
                self._send_json(200, {"archived": pid, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            # Archive task (preserves timesheets & audit history, #14)
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "tasks":
                tid = parts[2]
                existing = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (tid, ws_id)).fetchone()
                if existing:
                    if not has_permission(conn, user, "task.delete", ws_id, existing["project_id"]):
                        self._send_json(403, {"error": "Permission 'task.delete' required."})
                        return
                    parent_id = existing["parent_task_id"]
                    conn.execute("UPDATE tasks SET archived_at = ?, archived_by = ? WHERE id = ?", (now_iso, user["id"], tid))
                    conn.execute("UPDATE tasks SET archived_at = ?, archived_by = ? WHERE parent_task_id = ? AND archived_at IS NULL", (now_iso, user["id"], tid))
                    if parent_id:
                        recompute_task_rollup(conn, parent_id)
                    log_activity(conn, user["id"], "archived task", "task", existing["title"], existing["project_id"], ws_id)
                    record_audit(conn, ws_id, user, "task.archive", f"archived task '{existing['title']}'", "task", tid, before_obj={"archived_at": None}, after_obj={"archived_at": now_iso}, ip_address=ip)
                    conn.commit()
                    self._send_json(200, self._write_resp(conn, user, ws_id, {"deleted": tid, "archived": tid}, project_id=existing["project_id"], include_ws=inc_ws))
                    return
                self._send_json(200, {"deleted": tid})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "checklist":
                cid = parts[2]
                item = conn.execute("SELECT * FROM task_checklist_items WHERE id = ? AND workspace_id = ?", (cid, ws_id)).fetchone()
                if not item:
                    self._send_json(404, {"error": "Checklist item not found."})
                    return
                task = conn.execute("SELECT * FROM tasks WHERE id = ?", (item["task_id"],)).fetchone()
                if task and not has_permission(conn, user, "task.edit", ws_id, task["project_id"]):
                    self._send_json(403, {"error": "Permission 'task.edit' required."})
                    return
                conn.execute("DELETE FROM task_checklist_items WHERE id = ?", (cid,))
                if task:
                    recompute_task_rollup(conn, task["id"])
                conn.commit()
                updated_task = conn.execute("SELECT * FROM tasks WHERE id = ?", (item["task_id"],)).fetchone()
                self._send_json(200, self._write_resp(conn, user, ws_id, {"deleted": cid, "details": self._build_task_details(conn, ws_id, updated_task) if updated_task else None}, project_id=task["project_id"] if task else None, include_ws=inc_ws))
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "comments":
                cid = parts[2]
                cmt = conn.execute("SELECT * FROM task_comments WHERE id = ? AND workspace_id = ? AND deleted_at IS NULL", (cid, ws_id)).fetchone()
                if not cmt:
                    self._send_json(404, {"error": "Comment not found."})
                    return
                can_mod = has_permission(conn, user, "task.delete", ws_id, cmt["project_id"])
                if cmt["author_id"] != user["id"] and not can_mod:
                    self._send_json(403, {"error": "Only the comment author or project moderator can delete this comment."})
                    return
                conn.execute("UPDATE task_comments SET deleted_at = ? WHERE id = ?", (now_iso, cid))
                conn.commit()
                task = conn.execute("SELECT * FROM tasks WHERE id = ?", (cmt["task_id"],)).fetchone()
                self._send_json(200, self._write_resp(conn, user, ws_id, {"deleted": cid, "details": self._build_task_details(conn, ws_id, task) if task else None}, project_id=cmt["project_id"], include_ws=inc_ws))
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "attachments":
                aid = parts[2]
                att = conn.execute("SELECT * FROM attachments WHERE id = ? AND workspace_id = ?", (aid, ws_id)).fetchone()
                if not att:
                    self._send_json(404, {"error": "Attachment not found."})
                    return
                can_mod = has_permission(conn, user, "task.delete", ws_id, att["project_id"])
                if att["uploader_id"] != user["id"] and not can_mod:
                    self._send_json(403, {"error": "Only the uploader or moderator can delete this attachment."})
                    return
                delete_attachment_record(conn, dict(att))
                conn.commit()
                task = conn.execute("SELECT * FROM tasks WHERE id = ?", (att["task_id"],)).fetchone() if att["task_id"] else None
                self._send_json(200, self._write_resp(conn, user, ws_id, {"deleted": aid, "details": self._build_task_details(conn, ws_id, task) if task else None}, project_id=att["project_id"], include_ws=inc_ws))
                return

            if len(parts) == 4 and parts[0] == "api" and parts[1] == "timesheets" and parts[2] == "locks":
                if not has_permission(conn, user, "timesheet.approve", ws_id) and not has_permission(conn, user, "workspace.manage", ws_id):
                    self._send_json(403, {"error": "Permission denied."})
                    return
                conn.execute("DELETE FROM timesheet_period_locks WHERE id = ? AND workspace_id = ?", (parts[3], ws_id))
                conn.commit()
                self._send_json(200, {"deleted": parts[3], "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "timesheets":
                tsid = parts[2]
                existing = conn.execute("SELECT * FROM timesheets WHERE id = ? AND workspace_id = ?", (tsid, ws_id)).fetchone()
                if not existing:
                    self._send_json(404, {"error": "Timesheet entry not found"})
                    return
                lock_err = self._check_period_locked(conn, ws_id, existing["work_date"])
                if lock_err:
                    self._send_json(409, {"error": lock_err})
                    return
                can_approve = self._can_approve_project_timesheets(conn, user, ws_id, existing["project_id"])
                if not can_approve and existing["member_id"] != user["id"]:
                    self._send_json(403, {"error": "You can only delete your own timesheet entries."})
                    return
                if not can_approve and existing["status"] == "approved":
                    self._send_json(403, {"error": "Approved timesheets can only be modified by Approver/Admin."})
                    return
                conn.execute("DELETE FROM timesheets WHERE id = ?", (tsid,))
                if existing["task_id"]:
                    recompute_task_logged_hours(conn, existing["task_id"])
                record_audit(conn, ws_id, user, "timesheet.delete", f"deleted timesheet {tsid}", "timesheet", tsid, before_obj={"hours": existing["hours"], "status": existing["status"]}, ip_address=ip)
                conn.commit()
                self._send_json(200, self._write_resp(conn, user, ws_id, {"deleted": tsid}, project_id=existing["project_id"], include_ws=inc_ws))
                return

            if len(parts) == 4 and parts[0] == "api" and parts[1] == "calendars" and parts[2] == "holidays":
                if not has_permission(conn, user, "capacity.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                    return
                conn.execute("DELETE FROM holidays WHERE id = ? AND workspace_id = ?", (parts[3], ws_id))
                conn.commit()
                self._send_json(200, {"deleted": parts[3], "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 4 and parts[0] == "api" and parts[1] == "calendars" and parts[2] == "leaves":
                lv = conn.execute("SELECT * FROM member_leaves WHERE id = ? AND workspace_id = ?", (parts[3], ws_id)).fetchone()
                if lv and lv["member_id"] != user["id"] and not has_permission(conn, user, "capacity.manage", ws_id):
                    self._send_json(403, {"error": "Permission denied."})
                    return
                conn.execute("DELETE FROM member_leaves WHERE id = ? AND workspace_id = ?", (parts[3], ws_id))
                conn.commit()
                self._send_json(200, {"deleted": parts[3], "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "custom-fields":
                cfid = parts[2]
                cf = conn.execute("SELECT * FROM custom_fields WHERE id = ? AND workspace_id = ?", (cfid, ws_id)).fetchone()
                if not cf:
                    self._send_json(404, {"error": "Custom field not found."})
                    return
                if not has_permission(conn, user, "workflow.manage", ws_id, cf["project_id"]):
                    self._send_json(403, {"error": "Permission 'workflow.manage' required."})
                    return
                conn.execute("DELETE FROM custom_fields WHERE id = ?", (cfid,))
                conn.commit()
                self._send_json(200, {"deleted": cfid, "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "automations":
                if not has_permission(conn, user, "automation.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'automation.manage' required."})
                    return
                conn.execute("DELETE FROM automation_rules WHERE id = ? AND workspace_id = ?", (parts[2], ws_id))
                conn.commit()
                self._send_json(200, {"deleted": parts[2], "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "tokens":
                if not has_permission(conn, user, "integration.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'integration.manage' required."})
                    return
                conn.execute("UPDATE api_tokens SET revoked = 1 WHERE id = ? AND workspace_id = ?", (parts[2], ws_id))
                conn.commit()
                self._send_json(200, {"revoked": parts[2], "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "webhooks":
                if not has_permission(conn, user, "integration.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'integration.manage' required."})
                    return
                conn.execute("DELETE FROM webhooks WHERE id = ? AND workspace_id = ?", (parts[2], ws_id))
                conn.commit()
                self._send_json(200, {"deleted": parts[2], "workspace": compute_workspace_payload(conn, user, ws_id)})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "git-links":
                gl = conn.execute("SELECT * FROM task_git_links WHERE id = ? AND workspace_id = ?", (parts[2], ws_id)).fetchone()
                if gl:
                    conn.execute("DELETE FROM task_git_links WHERE id = ?", (parts[2],))
                    conn.commit()
                self._send_json(200, {"deleted": parts[2]})
                return

            if len(parts) == 3 and parts[0] == "api" and parts[1] == "external-links":
                el = conn.execute("SELECT * FROM task_external_links WHERE id = ? AND workspace_id = ?", (parts[2], ws_id)).fetchone()
                if el:
                    conn.execute("DELETE FROM task_external_links WHERE id = ?", (parts[2],))
                    conn.commit()
                self._send_json(200, {"deleted": parts[2]})
                return

            if len(parts) == 4 and parts[0] == "api" and parts[1] == "capacity" and parts[2] == "allocations":
                if not has_permission(conn, user, "capacity.manage", ws_id):
                    self._send_json(403, {"error": "Permission 'capacity.manage' required."})
                    return
                aid = parts[3]
                existing = conn.execute("SELECT * FROM capacity_allocations WHERE id = ? AND workspace_id = ?", (aid, ws_id)).fetchone()
                if not existing:
                    self._send_json(404, {"error": "Capacity allocation not found."})
                    return
                proj = conn.execute("SELECT name, code FROM projects WHERE id = ?", (existing["project_id"],)).fetchone()
                conn.execute("DELETE FROM capacity_allocations WHERE id = ?", (aid,))
                log_activity(conn, user["id"], "removed planned allocation from", "capacity", f"{proj['code']} · {proj['name']}" if proj else existing["project_id"], existing["project_id"], ws_id)
                conn.commit()
                self._send_json(200, self._write_resp(conn, user, ws_id, {"deleted": aid}, project_id=existing["project_id"], include_ws=inc_ws))
                return

            self._send_json(404, {"error": f"Unknown endpoint: {parsed.path}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
        finally:
            conn.close()


def main() -> None:
    load_dotenv()
    init_db()
    ensure_discussion_eod_column()
    start_timer_scheduler(get_conn)
    server = ThreadingHTTPServer((HOST, PORT), AxitexPythonServer)
    eod_thread, eod_stop_event = start_eod_scheduler()
    backup_thread, backup_stop_event = start_backup_scheduler(get_upload_root())
    print(f"[Axitex Project Hub] Pure Python {sys.version.split()[0]} server running at http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        eod_stop_event.set()
        eod_thread.join(timeout=5)
        backup_stop_event.set()
        backup_thread.join(timeout=5)
        server.server_close()


if __name__ == "__main__":
    main()
