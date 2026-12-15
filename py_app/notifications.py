"""Notifications engine (in-app, email, and web push) with preferences, opt-out, and retries."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import smtplib
import sqlite3
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage

NOTIFICATION_EVENTS = [
    {"key": "assigned", "label": "Task or Checklist Assigned"},
    {"key": "mentioned", "label": "Mentioned (@name) in Comments"},
    {"key": "due_soon", "label": "Task or Checklist Due Soon"},
    {"key": "timesheet_approved", "label": "Timesheet Approved"},
    {"key": "timesheet_returned", "label": "Timesheet Returned for Revision"},
    {"key": "automation", "label": "Automation & Overdue Alerts"},
    {"key": "timer_overdue", "label": "Work Timer Over Time (Progress under 70%)"},
    {"key": "eod_reminder", "label": "End-of-Day Update Reminders"},
]

VALID_EVENT_KEYS = {e["key"] for e in NOTIFICATION_EVENTS}


def _reply_hmac(task_id: str) -> str:
    secret = os.environ.get("AXITEX_MAIL_SECRET", "axitex-mail-reply-key").encode("utf-8")
    return hmac.new(secret, task_id.encode("utf-8"), hashlib.sha256).hexdigest()[:10]


def build_task_reply_address(conn: sqlite3.Connection, workspace_id: str, task_id: str) -> str:
    ws = conn.execute("SELECT mail_domain FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    domain = (ws["mail_domain"] if ws and ws["mail_domain"] else "axitex.local").strip()
    return f"reply+{task_id}-{_reply_hmac(task_id)}@{domain}"


def ensure_user_preferences(conn: sqlite3.Connection, workspace_id: str, member_id: str) -> list[dict]:
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    existing = conn.execute(
        "SELECT * FROM notification_preferences WHERE workspace_id = ? AND member_id = ?",
        (workspace_id, member_id),
    ).fetchall()
    by_event = {r["event_type"]: dict(r) for r in existing}
    shared_opt_token = next(
        (r["opt_out_token"] for r in existing if r["opt_out_token"]),
        None,
    ) or f"opt-{secrets.token_urlsafe(12)}"
    unsub_all = any(bool(r["unsubscribed_all"]) for r in existing)

    for ev in NOTIFICATION_EVENTS:
        ekey = ev["key"]
        if ekey not in by_event:
            conn.execute(
                """
                INSERT OR IGNORE INTO notification_preferences
                (workspace_id, member_id, event_type, in_app, email, push, unsubscribed_all, opt_out_token, updated_at)
                VALUES (?, ?, ?, 1, 1, 1, ?, ?, ?)
                """,
                (workspace_id, member_id, ekey, 1 if unsub_all else 0, shared_opt_token, now_iso),
            )
    rows = conn.execute(
        "SELECT * FROM notification_preferences WHERE workspace_id = ? AND member_id = ? ORDER BY event_type",
        (workspace_id, member_id),
    ).fetchall()
    return [dict(r) for r in rows]


def update_user_preferences(
    conn: sqlite3.Connection,
    workspace_id: str,
    member_id: str,
    preferences: list[dict] | None = None,
    unsubscribed_all: bool | None = None,
) -> list[dict]:
    ensure_user_preferences(conn, workspace_id, member_id)
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    if unsubscribed_all is not None:
        conn.execute(
            "UPDATE notification_preferences SET unsubscribed_all = ?, updated_at = ? WHERE workspace_id = ? AND member_id = ?",
            (1 if unsubscribed_all else 0, now_iso, workspace_id, member_id),
        )
    if isinstance(preferences, list):
        for item in preferences:
            if not isinstance(item, dict):
                continue
            ekey = str(item.get("event_type") or "").strip()
            if ekey not in VALID_EVENT_KEYS:
                continue
            conn.execute(
                """
                UPDATE notification_preferences
                SET in_app = ?, email = ?, push = ?, updated_at = ?
                WHERE workspace_id = ? AND member_id = ? AND event_type = ?
                """,
                (
                    1 if item.get("in_app", True) else 0,
                    1 if item.get("email", True) else 0,
                    1 if item.get("push", True) else 0,
                    now_iso,
                    workspace_id,
                    member_id,
                    ekey,
                ),
            )
    return ensure_user_preferences(conn, workspace_id, member_id)


def opt_out_by_token(conn: sqlite3.Connection, token: str) -> dict | None:
    row = conn.execute(
        "SELECT workspace_id, member_id FROM notification_preferences WHERE opt_out_token = ? LIMIT 1",
        (token.strip(),),
    ).fetchone()
    if not row:
        return None
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "UPDATE notification_preferences SET unsubscribed_all = 1, email = 0, push = 0, updated_at = ? WHERE workspace_id = ? AND member_id = ?",
        (now_iso, row["workspace_id"], row["member_id"]),
    )
    return {"workspace_id": row["workspace_id"], "member_id": row["member_id"], "unsubscribed_all": True}


def _send_smtp_or_outbox(
    conn: sqlite3.Connection,
    workspace_id: str,
    to_email: str,
    subject: str,
    body_text: str,
    body_html: str = "",
    reply_to: str | None = None,
    simulate_fail: bool = False,
) -> tuple[bool, str | None]:
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    outbox_id = f"mail-{uuid.uuid4().hex[:8]}"

    if simulate_fail or to_email.startswith("fail@"):
        err = "Simulated SMTP transient delivery failure"
        conn.execute(
            """
            INSERT INTO email_outbox (id, workspace_id, to_email, subject, body_text, body_html, reply_to, headers_json, status, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'failed', ?, ?)
            """,
            (outbox_id, workspace_id, to_email, subject, body_text, body_html, reply_to or "", "{}", err, now_iso),
        )
        return False, err

    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    if smtp_host:
        try:
            smtp_port = int(os.environ.get("SMTP_PORT", "587"))
            smtp_user = os.environ.get("SMTP_USER", "").strip()
            smtp_pass = os.environ.get("SMTP_PASS", "").strip()
            from_addr = os.environ.get("SMTP_FROM", "noreply@axitex.local").strip()
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = from_addr
            msg["To"] = to_email
            if reply_to:
                msg["Reply-To"] = reply_to
            msg.set_content(body_text)
            if body_html:
                msg.add_alternative(body_html, subtype="html")
            with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
                if os.environ.get("SMTP_TLS", "1") == "1":
                    server.starttls()
                if smtp_user:
                    server.login(smtp_user, smtp_pass)
                server.send_message(msg)
        except Exception as exc:
            err = str(exc)[:240]
            conn.execute(
                """
                INSERT INTO email_outbox (id, workspace_id, to_email, subject, body_text, body_html, reply_to, headers_json, status, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'failed', ?, ?)
                """,
                (outbox_id, workspace_id, to_email, subject, body_text, body_html, reply_to or "", "{}", err, now_iso),
            )
            return False, err

    conn.execute(
        """
        INSERT INTO email_outbox (id, workspace_id, to_email, subject, body_text, body_html, reply_to, headers_json, status, error, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'sent', '', ?)
        """,
        (
            outbox_id,
            workspace_id,
            to_email,
            subject,
            body_text,
            body_html,
            reply_to or "",
            json.dumps({"Reply-To": reply_to} if reply_to else {}),
            now_iso,
        ),
    )
    return True, None


def dispatch_notification(
    conn: sqlite3.Connection,
    workspace_id: str,
    member_id: str,
    event_type: str,
    title: str,
    body: str,
    link_type: str = "task",
    link_id: str | None = None,
    project_id: str | None = None,
    actor_id: str | None = None,
    force_fail_email: bool = False,
) -> dict | None:
    if not member_id:
        return None
    prefs = ensure_user_preferences(conn, workspace_id, member_id)
    pref = next((p for p in prefs if p["event_type"] == event_type), None)
    unsub_all = bool(pref and pref.get("unsubscribed_all"))
    opt_token = (pref.get("opt_out_token") if pref else None) or ""

    mem = conn.execute("SELECT id, name, email FROM team_members WHERE id = ?", (member_id,)).fetchone()
    if not mem:
        return None

    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    nid = f"n-{uuid.uuid4().hex[:8]}"

    in_app_enabled = bool(pref is None or (pref.get("in_app") and not unsub_all))
    if in_app_enabled:
        conn.execute(
            """
            INSERT INTO notifications (id, workspace_id, member_id, event_type, title, body, link_type, link_id, project_id, is_read, actor_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (nid, workspace_id, member_id, event_type, title[:160], body[:500], link_type, link_id, project_id, actor_id, now_iso),
        )

    reply_to = build_task_reply_address(conn, workspace_id, link_id) if (link_type == "task" and link_id) else None
    email_enabled = bool(pref and pref.get("email") and not unsub_all)
    push_enabled = bool(pref and pref.get("push") and not unsub_all)

    # Queue Email delivery
    if email_enabled and mem["email"]:
        did = f"nd-{uuid.uuid4().hex[:8]}"
        subject = f"[Axitex Hub] {title}"
        if link_type == "task" and link_id:
            subject = f"[Axitex Hub] {title} [Task:{link_id}]"
        opt_footer = f"\n\n--\nReply to this email to comment directly on the task.\nOpt out: /api/notifications/opt-out?token={opt_token}"
        payload = {
            "to_email": mem["email"],
            "subject": subject,
            "body_text": f"{body}{opt_footer}",
            "reply_to": reply_to,
            "simulate_fail": force_fail_email,
        }
        conn.execute(
            """
            INSERT INTO notification_deliveries
            (id, workspace_id, notification_id, member_id, channel, status, attempts, max_attempts, next_retry_at, last_error, payload_json, sent_at, created_at)
            VALUES (?, ?, ?, ?, 'email', 'pending', 0, 3, ?, '', ?, NULL, ?)
            """,
            (did, workspace_id, nid if in_app_enabled else None, member_id, now_iso, json.dumps(payload), now_iso),
        )
    else:
        did = f"nd-{uuid.uuid4().hex[:8]}"
        conn.execute(
            """
            INSERT INTO notification_deliveries
            (id, workspace_id, notification_id, member_id, channel, status, attempts, max_attempts, next_retry_at, last_error, payload_json, sent_at, created_at)
            VALUES (?, ?, ?, ?, 'email', 'opted_out', 0, 3, NULL, 'User opted out', '{}', NULL, ?)
            """,
            (did, workspace_id, nid if in_app_enabled else None, member_id, now_iso),
        )

    # Queue Web Push delivery if subscribed
    subs = conn.execute(
        "SELECT * FROM push_subscriptions WHERE workspace_id = ? AND member_id = ?",
        (workspace_id, member_id),
    ).fetchall()
    if push_enabled and subs:
        for sub in subs:
            pdid = f"nd-{uuid.uuid4().hex[:8]}"
            payload = {
                "endpoint": sub["endpoint"],
                "title": title,
                "body": body,
                "link_type": link_type,
                "link_id": link_id,
            }
            conn.execute(
                """
                INSERT INTO notification_deliveries
                (id, workspace_id, notification_id, member_id, channel, status, attempts, max_attempts, next_retry_at, last_error, payload_json, sent_at, created_at)
                VALUES (?, ?, ?, ?, 'push', 'pending', 0, 3, ?, '', ?, NULL, ?)
                """,
                (pdid, workspace_id, nid if in_app_enabled else None, member_id, now_iso, json.dumps(payload), now_iso),
            )

    process_delivery_queue(conn, workspace_id, only_notification_id=nid if in_app_enabled else None)
    row = conn.execute("SELECT * FROM notifications WHERE id = ?", (nid,)).fetchone()
    return dict(row) if row else None


def process_delivery_queue(
    conn: sqlite3.Connection,
    workspace_id: str,
    only_notification_id: str | None = None,
    force_due: bool = False,
) -> dict:
    now = datetime.utcnow()
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    sql = "SELECT * FROM notification_deliveries WHERE workspace_id = ? AND status IN ('pending', 'retrying')"
    params: list[object] = [workspace_id]
    if only_notification_id:
        sql += " AND notification_id = ?"
        params.append(only_notification_id)
    elif not force_due:
        sql += " AND (next_retry_at IS NULL OR next_retry_at <= ?)"
        params.append(now_iso)

    rows = conn.execute(sql, tuple(params)).fetchall()
    sent_cnt = 0
    retrying_cnt = 0
    failed_cnt = 0

    for row in rows:
        attempts = int(row["attempts"] or 0) + 1
        max_attempts = int(row["max_attempts"] or 3)
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except Exception:
            payload = {}

        ok = False
        err_msg: str | None = None
        if row["channel"] == "email":
            ok, err_msg = _send_smtp_or_outbox(
                conn,
                workspace_id,
                str(payload.get("to_email") or ""),
                str(payload.get("subject") or "Axitex Notification"),
                str(payload.get("body_text") or ""),
                reply_to=payload.get("reply_to"),
                simulate_fail=bool(payload.get("simulate_fail")),
            )
        elif row["channel"] == "push":
            endpoint = str(payload.get("endpoint") or "")
            if endpoint.startswith("browser://local") or endpoint.startswith("local://"):
                ok = True
            elif endpoint.startswith("http://") or endpoint.startswith("https://"):
                try:
                    req = urllib.request.Request(
                        endpoint,
                        data=json.dumps({"title": payload.get("title"), "body": payload.get("body")}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=4) as resp:
                        ok = 200 <= resp.status < 300
                        if not ok:
                            err_msg = f"Push endpoint returned {resp.status}"
                except Exception as exc:
                    err_msg = str(exc)[:200]
                    ok = False
            else:
                ok = True

        if ok:
            conn.execute(
                "UPDATE notification_deliveries SET status = 'sent', attempts = ?, last_error = '', sent_at = ? WHERE id = ?",
                (attempts, now_iso, row["id"]),
            )
            sent_cnt += 1
        else:
            if attempts >= max_attempts:
                conn.execute(
                    "UPDATE notification_deliveries SET status = 'failed', attempts = ?, last_error = ? WHERE id = ?",
                    (attempts, err_msg or "Max retries exceeded", row["id"]),
                )
                failed_cnt += 1
            else:
                # Exponential backoff: 60s * 2^(attempts-1)
                backoff_sec = 60 * (2 ** (attempts - 1))
                next_iso = (now + timedelta(seconds=backoff_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
                conn.execute(
                    "UPDATE notification_deliveries SET status = 'retrying', attempts = ?, next_retry_at = ?, last_error = ? WHERE id = ?",
                    (attempts, next_iso, err_msg or "Transient delivery error", row["id"]),
                )
                retrying_cnt += 1

    return {"processed": len(rows), "sent": sent_cnt, "retrying": retrying_cnt, "failed": failed_cnt}


def run_due_soon_sweep(conn: sqlite3.Connection, workspace_id: str, reference_date: str | None = None) -> list[dict]:
    """Find tasks and checklist items due within 2 days and notify assignees once per day."""
    today_str = reference_date or datetime.utcnow().strftime("%Y-%m-%d")
    try:
        ref_d = datetime.strptime(today_str, "%Y-%m-%d").date()
    except ValueError:
        ref_d = datetime.utcnow().date()
    soon_cutoff = (ref_d + timedelta(days=2)).isoformat()

    created: list[dict] = []
    tasks = conn.execute(
        """
        SELECT * FROM tasks
        WHERE workspace_id = ? AND status NOT IN ('completed', 'cancelled')
          AND due_date >= ? AND due_date <= ? AND assignee_id IS NOT NULL
        """,
        (workspace_id, ref_d.isoformat(), soon_cutoff),
    ).fetchall()

    for t in tasks:
        already = conn.execute(
            """
            SELECT id FROM notifications
            WHERE workspace_id = ? AND member_id = ? AND event_type = 'due_soon'
              AND link_id = ? AND substr(created_at, 1, 10) = ?
            """,
            (workspace_id, t["assignee_id"], t["id"], today_str),
        ).fetchone()
        if already:
            continue
        notif = dispatch_notification(
            conn,
            workspace_id,
            t["assignee_id"],
            "due_soon",
            f"Due soon: {t['title']}",
            f"Task '{t['title']}' is due on {t['due_date']}.",
            link_type="task",
            link_id=t["id"],
            project_id=t["project_id"],
        )
        if notif:
            created.append(notif)

    chk_items = conn.execute(
        """
        SELECT ci.*, t.title AS task_title, t.project_id
        FROM task_checklist_items ci
        JOIN tasks t ON t.id = ci.task_id
        WHERE ci.workspace_id = ? AND ci.is_done = 0
          AND ci.due_date IS NOT NULL AND ci.due_date != ''
          AND ci.due_date >= ? AND ci.due_date <= ?
          AND ci.assignee_id IS NOT NULL
        """,
        (workspace_id, ref_d.isoformat(), soon_cutoff),
    ).fetchall()

    for ci in chk_items:
        already = conn.execute(
            """
            SELECT id FROM notifications
            WHERE workspace_id = ? AND member_id = ? AND event_type = 'due_soon'
              AND link_id = ? AND substr(created_at, 1, 10) = ?
            """,
            (workspace_id, ci["assignee_id"], ci["id"], today_str),
        ).fetchone()
        if already:
            continue
        notif = dispatch_notification(
            conn,
            workspace_id,
            ci["assignee_id"],
            "due_soon",
            f"Checklist due soon: {ci['title']}",
            f"Checklist item '{ci['title']}' on task '{ci['task_title']}' is due on {ci['due_date']}.",
            link_type="task",
            link_id=ci["task_id"],
            project_id=ci["project_id"],
        )
        if notif:
            created.append(notif)

    return created


SERVICE_WORKER_JS = """self.addEventListener('push', function(event) {
  let data = { title: 'Axitex Project Hub', body: 'New workspace update' };
  try {
    if (event.data) data = event.data.json();
  } catch (e) {}
  event.waitUntil(
    self.registration.showNotification(data.title || 'Axitex Project Hub', {
      body: data.body || '',
      icon: '/favicon.ico',
      badge: '/favicon.ico',
      data: data
    })
  );
});

self.addEventListener('notificationclick', function(event) {
  event.notification.close();
  event.waitUntil(clients.openWindow('/'));
});
"""
