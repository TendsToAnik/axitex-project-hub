"""Integrations: Slack/Teams alerts, GitHub/GitLab links, Google Calendar/Drive, API tokens, and Webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta


def hash_api_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_api_token(
    conn: sqlite3.Connection,
    workspace_id: str,
    name: str,
    scopes: list[str],
    created_by: str,
    expires_days: int | None = 365,
) -> tuple[dict, str]:
    raw_token = f"axk_{secrets.token_urlsafe(28)}"
    prefix = raw_token[:12]
    tid = f"tok-{uuid.uuid4().hex[:8]}"
    now = datetime.utcnow()
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_iso = (now + timedelta(days=expires_days)).strftime("%Y-%m-%dT%H:%M:%SZ") if expires_days else None
    clean_scopes = [str(s).strip() for s in (scopes or ["read"]) if str(s).strip()] or ["read"]
    conn.execute(
        """
        INSERT INTO api_tokens (id, workspace_id, name, token_prefix, token_hash, scopes_json, created_by, last_used_at, expires_at, revoked, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, 0, ?)
        """,
        (tid, workspace_id, name.strip()[:80], prefix, hash_api_token(raw_token), json.dumps(clean_scopes), created_by, exp_iso, now_iso),
    )
    row = conn.execute("SELECT id, workspace_id, name, token_prefix, scopes_json, created_by, last_used_at, expires_at, revoked, created_at FROM api_tokens WHERE id = ?", (tid,)).fetchone()
    d = dict(row)
    d["scopes"] = clean_scopes
    return d, raw_token


def authenticate_api_token(conn: sqlite3.Connection, raw_token: str) -> dict | None:
    if not raw_token or not raw_token.startswith("axk_"):
        return None
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    row = conn.execute(
        """
        SELECT * FROM api_tokens
        WHERE token_hash = ? AND revoked = 0 AND (expires_at IS NULL OR expires_at > ?)
        """,
        (hash_api_token(raw_token), now_iso),
    ).fetchone()
    if not row:
        return None
    conn.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (now_iso, row["id"]))
    try:
        scopes = json.loads(row["scopes_json"] or '["read"]')
    except Exception:
        scopes = ["read"]
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "name": row["name"],
        "scopes": scopes,
        "created_by": row["created_by"],
    }


def list_api_tokens(conn: sqlite3.Connection, workspace_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT id, workspace_id, name, token_prefix, scopes_json, created_by, last_used_at, expires_at, revoked, created_at FROM api_tokens WHERE workspace_id = ? ORDER BY created_at DESC",
        (workspace_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["scopes"] = json.loads(d.get("scopes_json") or '["read"]')
        except Exception:
            d["scopes"] = ["read"]
        d["revoked"] = bool(d.get("revoked"))
        out.append(d)
    return out


def upsert_integration_config(
    conn: sqlite3.Connection,
    workspace_id: str,
    provider: str,
    name: str,
    config: dict,
    enabled: bool = True,
) -> dict:
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    existing = conn.execute(
        "SELECT id FROM integration_configs WHERE workspace_id = ? AND provider = ?",
        (workspace_id, provider),
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE integration_configs SET name = ?, config_json = ?, enabled = ?, updated_at = ? WHERE id = ?",
            (name[:80], json.dumps(config or {}), 1 if enabled else 0, now_iso, existing["id"]),
        )
        iid = existing["id"]
    else:
        iid = f"int-{uuid.uuid4().hex[:8]}"
        conn.execute(
            "INSERT INTO integration_configs (id, workspace_id, provider, name, config_json, enabled, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (iid, workspace_id, provider, name[:80], json.dumps(config or {}), 1 if enabled else 0, now_iso),
        )
    row = conn.execute("SELECT * FROM integration_configs WHERE id = ?", (iid,)).fetchone()
    d = dict(row)
    d["config"] = json.loads(d.get("config_json") or "{}")
    d["enabled"] = bool(d.get("enabled"))
    return d


def list_integrations(conn: sqlite3.Connection, workspace_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM integration_configs WHERE workspace_id = ? ORDER BY provider ASC",
        (workspace_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["config"] = json.loads(d.get("config_json") or "{}")
        except Exception:
            d["config"] = {}
        d["enabled"] = bool(d.get("enabled"))
        out.append(d)
    return out


def _post_json_webhook(url: str, payload: dict, extra_headers: dict[str, str] | None = None) -> tuple[int, str | None]:
    if not url or url.startswith("mock://") or url.startswith("local://"):
        return 200, None
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "Axitex-Project-Hub/4.0"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=4) as resp:
            return resp.status, None
    except urllib.error.HTTPError as he:
        return he.code, f"HTTP {he.code}"
    except Exception as exc:
        return 0, str(exc)[:200]


def send_chat_alerts(
    conn: sqlite3.Connection,
    workspace_id: str,
    title: str,
    text: str,
    project_code: str = "",
) -> list[dict]:
    """Dispatch Slack and Microsoft Teams webhook alerts if configured and enabled."""
    configs = list_integrations(conn, workspace_id)
    results: list[dict] = []
    for cfg in configs:
        if not cfg["enabled"] or cfg["provider"] not in ("slack", "teams"):
            continue
        webhook_url = str(cfg["config"].get("webhook_url") or "").strip()
        if not webhook_url:
            continue
        if cfg["provider"] == "slack":
            payload = {
                "text": f"*[{project_code or 'Axitex'}]* {title}\n{text}",
                "blocks": [
                    {"type": "section", "text": {"type": "mrkdwn", "text": f"*{title}*\n{text}"}},
                ],
            }
        else:
            payload = {
                "@type": "MessageCard",
                "@context": "http://schema.org/extensions",
                "themeColor": "8B1E20",
                "summary": title,
                "sections": [{"activityTitle": title, "activitySubtitle": project_code or "Axitex Hub", "text": text}],
            }
        status_code, err = _post_json_webhook(webhook_url, payload)
        results.append({"provider": cfg["provider"], "status_code": status_code, "error": err})
    return results


def emit_webhook_event(conn: sqlite3.Connection, workspace_id: str, event_type: str, data: dict) -> list[dict]:
    """Deliver signed HMAC-SHA256 payloads to subscribed outbound webhooks."""
    rows = conn.execute(
        "SELECT * FROM webhooks WHERE workspace_id = ? AND enabled = 1",
        (workspace_id,),
    ).fetchall()
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    results: list[dict] = []
    for wh in rows:
        try:
            events = json.loads(wh["events_json"] or "[]")
        except Exception:
            events = []
        if events and "*" not in events and event_type not in events:
            continue

        envelope = {
            "id": f"evt-{uuid.uuid4().hex[:8]}",
            "event": event_type,
            "workspace_id": workspace_id,
            "timestamp": now_iso,
            "data": data,
        }
        raw_body = json.dumps(envelope, sort_keys=True)
        sig = hmac.new(
            str(wh["secret"] or "").encode("utf-8"),
            raw_body.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        status_code, err = _post_json_webhook(
            wh["url"],
            envelope,
            extra_headers={
                "X-Axitex-Event": event_type,
                "X-Axitex-Signature": f"sha256={sig}",
            },
        )
        del_status = "sent" if (200 <= status_code < 300) else "failed"
        did = f"whd-{uuid.uuid4().hex[:8]}"
        conn.execute(
            """
            INSERT INTO webhook_deliveries
            (id, workspace_id, webhook_id, event_type, payload_json, response_status, status, attempts, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (did, workspace_id, wh["id"], event_type, raw_body[:4000], status_code, del_status, err or "", now_iso),
        )
        results.append({"delivery_id": did, "webhook_id": wh["id"], "status": del_status, "response_status": status_code, "error": err})
    return results


def link_git_item(
    conn: sqlite3.Connection,
    workspace_id: str,
    task_id: str,
    provider: str,
    link_type: str,
    repo: str,
    ref_id: str,
    title: str,
    url: str,
    status: str = "open",
    author: str = "",
) -> dict:
    lid = f"git-{uuid.uuid4().hex[:8]}"
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO task_git_links
        (id, workspace_id, task_id, provider, link_type, repo, ref_id, title, url, status, author, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (lid, workspace_id, task_id, provider, link_type, repo[:120], ref_id[:80], title[:200], url[:400], status[:40], author[:80], now_iso),
    )
    row = conn.execute("SELECT * FROM task_git_links WHERE id = ?", (lid,)).fetchone()
    return dict(row)


def process_git_webhook(conn: sqlite3.Connection, workspace_id: str, provider: str, payload: dict) -> list[dict]:
    """Parse GitHub or GitLab push/PR/MR webhook payloads and auto-link matching task IDs (e.g. t-204)."""
    provider = provider.lower()
    linked: list[dict] = []
    repo = (
        payload.get("repository", {}).get("full_name")
        or payload.get("project", {}).get("path_with_namespace")
        or "axitex/repo"
    )
    task_pattern = re.compile(r"\b(t-[a-zA-Z0-9]{3,12})\b")

    # Commits (GitHub/GitLab push event)
    for c in payload.get("commits") or []:
        msg = str(c.get("message") or "")
        for tid in set(task_pattern.findall(msg)):
            t = conn.execute("SELECT id FROM tasks WHERE id = ? AND workspace_id = ?", (tid, workspace_id)).fetchone()
            if t:
                sha = str(c.get("id") or c.get("sha") or "")[:12]
                author = str((c.get("author") or {}).get("name") or "")
                linked.append(
                    link_git_item(
                        conn, workspace_id, tid, provider, "commit", repo, sha,
                        msg.splitlines()[0][:160], str(c.get("url") or ""), "committed", author,
                    )
                )

    # Pull Request (GitHub) / Merge Request (GitLab)
    pr = payload.get("pull_request") or payload.get("object_attributes")
    if isinstance(pr, dict):
        text_blob = f"{pr.get('title') or ''} {pr.get('body') or ''} {pr.get('description') or ''} {(pr.get('head') or {}).get('ref') or pr.get('source_branch') or ''}"
        for tid in set(task_pattern.findall(text_blob)):
            t = conn.execute("SELECT id FROM tasks WHERE id = ? AND workspace_id = ?", (tid, workspace_id)).fetchone()
            if t:
                num = str(pr.get("number") or pr.get("iid") or pr.get("id") or "PR")
                kind = "mr" if provider == "gitlab" else "pr"
                state = str(pr.get("state") or ("merged" if pr.get("merged") else "open"))
                url = str(pr.get("html_url") or pr.get("url") or "")
                author = str((pr.get("user") or {}).get("login") or (payload.get("user") or {}).get("username") or "")
                linked.append(
                    link_git_item(
                        conn, workspace_id, tid, provider, kind, repo, f"#{num}",
                        str(pr.get("title") or f"{kind.upper()} #{num}")[:160], url, state, author,
                    )
                )
    return linked


def build_google_calendar_url(task: dict, project: dict | None = None) -> str:
    start_d = str(task.get("start_date") or "2026-12-01").replace("-", "")
    due_d = str(task.get("due_date") or "2026-12-02").replace("-", "")
    title = f"[{project['code'] if project else 'Axitex'}] {task.get('title', 'Task')}"
    details = str(task.get("description") or "")
    params = urllib.parse.urlencode(
        {
            "action": "TEMPLATE",
            "text": title,
            "dates": f"{start_d}/{due_d}",
            "details": details,
        }
    )
    return f"https://calendar.google.com/calendar/render?{params}"


def build_task_ics(task: dict, project: dict | None = None) -> str:
    start_d = str(task.get("start_date") or "2026-12-01").replace("-", "")
    due_d = str(task.get("due_date") or "2026-12-02").replace("-", "")
    summary = f"[{project['code'] if project else 'Axitex'}] {task.get('title', 'Task')}".replace("\n", " ")
    desc = str(task.get("description") or "").replace("\n", "\\n")
    uid = f"{task.get('id', 'task')}@axitex.local"
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Axitex Software//Project Hub//EN\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{stamp}\r\n"
        f"DTSTART;VALUE=DATE:{start_d}\r\n"
        f"DTEND;VALUE=DATE:{due_d}\r\n"
        f"SUMMARY:{summary}\r\n"
        f"DESCRIPTION:{desc}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
