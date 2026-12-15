"""Immutable audit log, CSV export, and retention policy enforcement."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_audit(
    conn: sqlite3.Connection,
    workspace_id: str | None,
    actor: dict | None,
    event_type: str,
    action: str,
    target_type: str,
    target_id: str | None = None,
    before_obj: dict | None = None,
    after_obj: dict | None = None,
    status: str = "success",
    detail: str = "",
    ip_address: str = "",
    user_agent: str = "",
) -> str:
    aid = f"aud-{uuid.uuid4().hex[:10]}"
    now_iso = utc_now_iso()
    actor_id = actor.get("id") if isinstance(actor, dict) else None
    actor_login = (actor.get("login_id") or actor.get("name") or "") if isinstance(actor, dict) else ""
    conn.execute(
        """
        INSERT INTO audit_log
        (id, workspace_id, actor_id, actor_login, event_type, action, target_type, target_id, before_json, after_json, ip_address, user_agent, status, detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            aid,
            workspace_id or "",
            actor_id,
            str(actor_login)[:80],
            str(event_type)[:60],
            str(action)[:120],
            str(target_type)[:60],
            str(target_id or "")[:80],
            json.dumps(before_obj, sort_keys=True) if before_obj is not None else "",
            json.dumps(after_obj, sort_keys=True) if after_obj is not None else "",
            str(ip_address)[:64],
            str(user_agent)[:160],
            str(status)[:24],
            str(detail)[:300],
            now_iso,
        ),
    )
    return aid


def query_audit_logs(
    conn: sqlite3.Connection,
    workspace_id: str,
    event_type: str = "",
    actor_id: str = "",
    target_type: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    clauses = ["(workspace_id = ? OR workspace_id = '')"]
    params: list[object] = [workspace_id]
    if event_type:
        clauses.append("event_type LIKE ?")
        params.append(f"{event_type}%")
    if actor_id:
        clauses.append("actor_id = ?")
        params.append(actor_id)
    if target_type:
        clauses.append("target_type = ?")
        params.append(target_type)
    if date_from:
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(date_to)

    where_sql = " WHERE " + " AND ".join(clauses)
    total = conn.execute(f"SELECT COUNT(*) FROM audit_log{where_sql}", tuple(params)).fetchone()[0]
    lim = max(1, min(200, int(limit)))
    off = max(0, int(offset))
    rows = conn.execute(
        f"SELECT * FROM audit_log{where_sql} ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
        tuple(params) + (lim, off),
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        try:
            d["before"] = json.loads(d["before_json"]) if d.get("before_json") else None
        except Exception:
            d["before"] = None
        try:
            d["after"] = json.loads(d["after_json"]) if d.get("after_json") else None
        except Exception:
            d["after"] = None
        items.append(d)
    return {
        "logs": items,
        "total": total,
        "limit": lim,
        "offset": off,
        "has_more": (off + len(items)) < total,
    }


def export_audit_csv(conn: sqlite3.Connection, workspace_id: str, actor: dict, ip_address: str = "") -> str:
    res = query_audit_logs(conn, workspace_id, limit=200, offset=0)
    record_audit(
        conn,
        workspace_id,
        actor,
        "export.audit_csv",
        "exported immutable audit log CSV",
        "audit_log",
        workspace_id,
        after_obj={"exported_rows": len(res["logs"])},
        ip_address=ip_address,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "UTC Timestamp", "Actor Login", "Event Type", "Action", "Target Type", "Target ID", "Status", "Before", "After", "Detail", "IP"])
    for item in res["logs"]:
        writer.writerow([
            item["id"],
            item["created_at"],
            item["actor_login"],
            item["event_type"],
            item["action"],
            item["target_type"],
            item["target_id"],
            item["status"],
            item.get("before_json") or "",
            item.get("after_json") or "",
            item.get("detail") or "",
            item.get("ip_address") or "",
        ])
    return buf.getvalue()


def get_retention_policy(conn: sqlite3.Connection, workspace_id: str) -> dict:
    row = conn.execute("SELECT * FROM retention_policies WHERE workspace_id = ?", (workspace_id,)).fetchone()
    if row:
        return dict(row)
    return {
        "workspace_id": workspace_id,
        "audit_days": 365,
        "archive_days": 180,
        "attachment_days": 365,
        "notification_days": 90,
        "updated_by": None,
        "updated_at": utc_now_iso(),
    }


def upsert_retention_policy(
    conn: sqlite3.Connection,
    workspace_id: str,
    actor: dict,
    audit_days: int,
    archive_days: int,
    attachment_days: int,
    notification_days: int,
) -> dict:
    prev = get_retention_policy(conn, workspace_id)
    now_iso = utc_now_iso()
    conn.execute(
        """
        INSERT INTO retention_policies (workspace_id, audit_days, archive_days, attachment_days, notification_days, updated_by, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(workspace_id) DO UPDATE SET
            audit_days = excluded.audit_days,
            archive_days = excluded.archive_days,
            attachment_days = excluded.attachment_days,
            notification_days = excluded.notification_days,
            updated_by = excluded.updated_by,
            updated_at = excluded.updated_at
        """,
        (workspace_id, max(30, int(audit_days)), max(7, int(archive_days)), max(7, int(attachment_days)), max(7, int(notification_days)), actor["id"], now_iso),
    )
    nxt = get_retention_policy(conn, workspace_id)
    record_audit(
        conn, workspace_id, actor, "admin.retention_policy",
        "updated data retention policy", "retention_policy", workspace_id,
        before_obj=prev, after_obj=nxt,
    )
    return nxt


def apply_retention_policy(conn: sqlite3.Connection, workspace_id: str, actor: dict) -> dict:
    """Clean expired sessions and old read notifications per policy; archived projects/tasks and audit logs are preserved."""
    pol = get_retention_policy(conn, workspace_id)
    now = datetime.now(timezone.utc)
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    notif_cutoff = (now - timedelta(days=int(pol["notification_days"]))).strftime("%Y-%m-%dT%H:%M:%SZ")

    cur1 = conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso,))
    cur2 = conn.execute(
        "DELETE FROM notifications WHERE workspace_id = ? AND is_read = 1 AND created_at < ?",
        (workspace_id, notif_cutoff),
    )
    summary = {
        "expired_sessions_purged": cur1.rowcount,
        "old_read_notifications_purged": cur2.rowcount,
        "audit_logs_preserved": True,
        "archived_projects_preserved": True,
    }
    record_audit(
        conn, workspace_id, actor, "retention.run",
        "applied retention policy", "retention_policy", workspace_id,
        after_obj=summary,
    )
    return summary
