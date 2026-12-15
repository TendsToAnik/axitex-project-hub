"""Mail integration: inbound email -> task/comment creation and outbound project reports."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime

from py_app.attachments import decode_attachment_payload, save_attachment_file
from py_app.notifications import _send_smtp_or_outbox, dispatch_notification


def build_project_inbound_address(project: dict, mail_domain: str = "axitex.local") -> str:
    code_slug = re.sub(r"[^a-z0-9-]+", "-", str(project.get("code") or project["id"]).lower()).strip("-")
    return f"proj+{code_slug}@{mail_domain or 'axitex.local'}"


def strip_quoted_email_reply(body_text: str) -> str:
    lines = []
    for line in str(body_text or "").splitlines():
        s = line.strip()
        if s.startswith(">"):
            continue
        if re.match(r"^On .+ wrote:$", s, flags=re.IGNORECASE):
            break
        if s in ("--- Original Message ---", "--"):
            break
        lines.append(line)
    return "\n".join(lines).strip()


def extract_mention_member_ids(conn: sqlite3.Connection, workspace_id: str, project_id: str, body: str) -> tuple[list[str], list[str]]:
    """Resolve @mentions strictly limited to members who can see the project."""
    tokens = re.findall(r"@([A-Za-z0-9._-]+)", str(body or ""))
    if not tokens:
        return [], []

    # Members who can see the project: workspace admins / project.view_all OR project_members
    ws_members = conn.execute(
        """
        SELECT tm.id, tm.login_id, tm.name, wm.role_id
        FROM workspace_members wm
        JOIN team_members tm ON tm.id = wm.member_id
        WHERE wm.workspace_id = ?
        """,
        (workspace_id,),
    ).fetchall()
    pm_ids = {
        r["member_id"]
        for r in conn.execute("SELECT member_id FROM project_members WHERE project_id = ?", (project_id,)).fetchall()
    }
    visible_members = []
    all_ws_members = []
    for m in ws_members:
        all_ws_members.append(dict(m))
        if m["role_id"] in ("admin", "approver") or m["id"] in pm_ids:
            visible_members.append(dict(m))

    mentioned_ids: list[str] = []
    ignored_tokens: list[str] = []
    for tok in tokens:
        tlow = tok.lower()
        match = None
        for m in visible_members:
            first = m["name"].split()[0].lower() if m["name"] else ""
            if m["login_id"].lower() == tlow or first == tlow or m["login_id"].split(".")[0].lower() == tlow:
                match = m
                break
        if match:
            if match["id"] not in mentioned_ids:
                mentioned_ids.append(match["id"])
        else:
            # Check if it refers to someone outside project visibility
            for m in all_ws_members:
                first = m["name"].split()[0].lower() if m["name"] else ""
                if m["login_id"].lower() == tlow or first == tlow:
                    ignored_tokens.append(tok)
                    break
    return mentioned_ids, ignored_tokens


def process_inbound_email(conn: sqlite3.Connection, workspace_id: str, payload: dict) -> tuple[dict | None, str | None, int]:
    from_email = str(payload.get("from_email") or "").strip().lower()
    to_email = str(payload.get("to_email") or "").strip().lower()
    subject = str(payload.get("subject") or "").strip()
    body_text = str(payload.get("body_text") or "").strip()
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    if not from_email or not to_email:
        return None, "from_email and to_email are required.", 400

    sender = conn.execute(
        """
        SELECT tm.*, wm.role_id AS workspace_role
        FROM team_members tm
        JOIN workspace_members wm ON wm.member_id = tm.id AND wm.workspace_id = ?
        WHERE LOWER(tm.email) = ?
        """,
        (workspace_id, from_email),
    ).fetchone()
    if not sender:
        return None, f"Sender '{from_email}' is not a member of this workspace.", 403
    if sender["workspace_role"] == "read_only":
        return None, "Read-only users cannot create tasks or comments via email.", 403

    # 1. Check if replying to a task notification email (reply+<task_id>-... or [Task:<id>])
    task_id = None
    m_reply = re.search(r"reply\+([a-zA-Z0-9-]+)-[a-f0-9]+@", to_email)
    if m_reply:
        task_id = m_reply.group(1)
    if not task_id:
        m_subj = re.search(r"\[Task:([a-zA-Z0-9-]+)\]", subject)
        if m_subj:
            task_id = m_subj.group(1)

    if task_id:
        task = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND workspace_id = ?",
            (task_id, workspace_id),
        ).fetchone()
        if not task:
            return None, f"Referenced task '{task_id}' not found in workspace.", 404
        is_pm = conn.execute(
            "SELECT 1 FROM project_members WHERE project_id = ? AND member_id = ?",
            (task["project_id"], sender["id"]),
        ).fetchone()
        if sender["workspace_role"] != "admin" and not is_pm:
            return None, "Sender does not have project access to comment on this task.", 403

        clean_comment = strip_quoted_email_reply(body_text) or subject or "(Email reply)"
        cid = f"cmt-{uuid.uuid4().hex[:8]}"
        mentions, _ = extract_mention_member_ids(conn, workspace_id, task["project_id"], clean_comment)
        conn.execute(
            """
            INSERT INTO task_comments (id, workspace_id, project_id, task_id, author_id, body, mentions_json, edited_at, deleted_at, source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, 'email', ?)
            """,
            (cid, workspace_id, task["project_id"], task_id, sender["id"], clean_comment, json.dumps(mentions), now_iso),
        )
        for mid in mentions:
            if mid != sender["id"]:
                dispatch_notification(
                    conn, workspace_id, mid, "mentioned",
                    f"{sender['name']} mentioned you via email",
                    clean_comment[:240], link_type="task", link_id=task_id, project_id=task["project_id"], actor_id=sender["id"],
                )
        for att in payload.get("attachments") or []:
            if isinstance(att, dict):
                fname, mtype, data, dec_err = decode_attachment_payload(att)
                if not dec_err:
                    save_attachment_file(conn, workspace_id, task["project_id"], sender["id"], fname, mtype, data, task_id=task_id, comment_id=cid)

        log_id = f"mailin-{uuid.uuid4().hex[:8]}"
        conn.execute(
            """
            INSERT INTO mail_inbound_log (id, workspace_id, from_email, to_email, subject, action_taken, target_id, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'comment_created', ?, 'processed', ?)
            """,
            (log_id, workspace_id, from_email, to_email, subject[:160], cid, now_iso),
        )
        return {"action": "comment_created", "comment_id": cid, "task_id": task_id}, None, 201

    # 2. Otherwise match project inbound address (proj+<code>@...)
    proj = None
    m_proj = re.search(r"proj\+([a-zA-Z0-9-]+)@", to_email)
    if m_proj:
        slug = m_proj.group(1).lower()
        for p in conn.execute("SELECT * FROM projects WHERE workspace_id = ?", (workspace_id,)).fetchall():
            pcode = re.sub(r"[^a-z0-9-]+", "-", p["code"].lower()).strip("-")
            if pcode == slug or p["id"].lower() == slug:
                proj = p
                break
    if not proj and payload.get("project_id"):
        proj = conn.execute("SELECT * FROM projects WHERE id = ? AND workspace_id = ?", (payload["project_id"], workspace_id)).fetchone()
    if not proj:
        return None, f"Could not resolve target project from address '{to_email}'.", 404

    is_pm = conn.execute(
        "SELECT 1 FROM project_members WHERE project_id = ? AND member_id = ?",
        (proj["id"], sender["id"]),
    ).fetchone()
    if sender["workspace_role"] != "admin" and not is_pm:
        return None, "Sender does not have access to create tasks in this project.", 403

    title = (subject or "Email Task")[:140]
    tid = f"t-{uuid.uuid4().hex[:6]}"
    max_pos = conn.execute("SELECT COALESCE(MAX(position), -1) FROM tasks WHERE workspace_id = ? AND status = 'planned'", (workspace_id,)).fetchone()[0]
    conn.execute(
        """
        INSERT INTO tasks (id, workspace_id, project_id, title, description, status, priority, assignee_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, updated_at)
        VALUES (?, ?, ?, ?, ?, 'planned', 'medium', ?, ?, ?, 0, 8.0, 0.0, 0, NULL, ?, 'Email', ?)
        """,
        (tid, workspace_id, proj["id"], title, body_text[:1000], sender["id"], now_iso[:10], proj["end_date"], max_pos + 1, now_iso),
    )
    for att in payload.get("attachments") or []:
        if isinstance(att, dict):
            fname, mtype, data, dec_err = decode_attachment_payload(att)
            if not dec_err:
                save_attachment_file(conn, workspace_id, proj["id"], sender["id"], fname, mtype, data, task_id=tid)

    log_id = f"mailin-{uuid.uuid4().hex[:8]}"
    conn.execute(
        """
        INSERT INTO mail_inbound_log (id, workspace_id, from_email, to_email, subject, action_taken, target_id, status, created_at)
        VALUES (?, ?, ?, ?, ?, 'task_created', ?, 'processed', ?)
        """,
        (log_id, workspace_id, from_email, to_email, subject[:160], tid, now_iso),
    )
    return {"action": "task_created", "task_id": tid, "project_id": proj["id"]}, None, 201


def send_project_report_email(
    conn: sqlite3.Connection,
    workspace_id: str,
    sender: dict,
    recipients: list[str],
    project_id: str | None = None,
) -> dict:
    ws = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    ws_name = ws["name"] if ws else "Axitex Project Hub"
    if project_id and project_id != "all":
        projects = [dict(r) for r in conn.execute("SELECT * FROM projects WHERE workspace_id = ? AND id = ?", (workspace_id, project_id)).fetchall()]
    else:
        projects = [dict(r) for r in conn.execute("SELECT * FROM projects WHERE workspace_id = ? ORDER BY created_at", (workspace_id,)).fetchall()]

    lines = [f"{ws_name} — Project Status & Effort Report", f"Generated by: {sender['name']}", ""]
    html_rows = []
    for p in projects:
        tasks = conn.execute("SELECT * FROM tasks WHERE workspace_id = ? AND project_id = ? AND status != 'cancelled'", (workspace_id, p["id"])).fetchall()
        done_cnt = sum(1 for t in tasks if t["status"] == "completed")
        logged_h = conn.execute("SELECT COALESCE(SUM(hours), 0) FROM timesheets WHERE workspace_id = ? AND project_id = ?", (workspace_id, p["id"])).fetchone()[0]
        lines.append(f"- [{p['code']}] {p['name']} ({p['status']}): {done_cnt}/{len(tasks)} tasks complete, {logged_h:.1f}h / {p['budget_hours']}h logged")
        html_rows.append(
            f"<tr><td>{p['code']}</td><td>{p['name']}</td><td>{p['status']}</td><td>{done_cnt}/{len(tasks)}</td><td>{logged_h:.1f}h / {p['budget_hours']}h</td></tr>"
        )

    body_text = "\n".join(lines)
    body_html = (
        f"<h2>{ws_name} — Status Report</h2>"
        f"<p>Prepared by {sender['name']}</p>"
        "<table border='1' cellpadding='6' cellspacing='0'>"
        "<tr><th>Code</th><th>Project</th><th>Status</th><th>Tasks</th><th>Effort</th></tr>"
        + "".join(html_rows)
        + "</table>"
    )
    subject = f"[{ws_name}] Project Status Report"

    sent_to = []
    for addr in recipients:
        clean = str(addr or "").strip()
        if not clean:
            continue
        ok, err = _send_smtp_or_outbox(conn, workspace_id, clean, subject, body_text, body_html=body_html)
        sent_to.append({"email": clean, "sent": ok, "error": err})
    return {"subject": subject, "recipients": sent_to, "preview": body_text}
