"""Automations engine: event-driven and scheduled 'when X happens, do Y' rules."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from py_app.integrations import send_chat_alerts
from py_app.notifications import dispatch_notification


def _record_run(
    conn: sqlite3.Connection,
    workspace_id: str,
    rule_id: str,
    task_id: str | None,
    status: str,
    detail: str,
) -> None:
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO automation_runs (id, workspace_id, rule_id, task_id, status, detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"arun-{uuid.uuid4().hex[:8]}", workspace_id, rule_id, task_id, status, detail[:300], now_iso),
    )
    conn.execute(
        "UPDATE automation_rules SET last_run_at = ?, run_count = run_count + 1 WHERE id = ?",
        (now_iso, rule_id),
    )


def _execute_rule_action(
    conn: sqlite3.Connection,
    workspace_id: str,
    rule: dict,
    task: dict | None,
    actor_id: str | None = None,
    depth: int = 0,
) -> str:
    action_type = rule["action_type"]
    try:
        cfg = json.loads(rule.get("action_config_json") or "{}")
    except Exception:
        cfg = {}
    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    if action_type == "move_status" and task:
        target_status = str(cfg.get("target_status") or "in_review")
        if task["status"] != target_status:
            prev_status = task["status"]
            new_prog = 100 if target_status == "completed" else (85 if target_status == "in_review" and int(task.get("progress") or 0) < 85 else task.get("progress", 0))
            conn.execute(
                "UPDATE tasks SET status = ?, progress = ?, updated_at = ? WHERE id = ?",
                (target_status, new_prog, now_iso, task["id"]),
            )
            if depth < 3:
                fire_automations_for_event(
                    conn,
                    workspace_id,
                    "status_changed",
                    task["id"],
                    context={"from_status": prev_status, "to_status": target_status},
                    actor_id=actor_id,
                    depth=depth + 1,
                )
            return f"Moved task '{task['title']}' to '{target_status}'"
        return f"Task '{task['title']}' already in '{target_status}'"

    if action_type == "assign_reviewer" and task:
        reviewer_id = str(cfg.get("member_id") or "")
        if not reviewer_id:
            proj = conn.execute("SELECT lead_id FROM projects WHERE id = ?", (task["project_id"],)).fetchone()
            reviewer_id = proj["lead_id"] if proj else ""
        if reviewer_id:
            conn.execute(
                "UPDATE tasks SET reviewer_id = ?, updated_at = ? WHERE id = ?",
                (reviewer_id, now_iso, task["id"]),
            )
            dispatch_notification(
                conn,
                workspace_id,
                reviewer_id,
                "assigned",
                f"Review requested: {task['title']}",
                f"Automation '{rule['name']}' assigned you as reviewer for '{task['title']}'.",
                link_type="task",
                link_id=task["id"],
                project_id=task["project_id"],
                actor_id=actor_id,
            )
            return f"Assigned reviewer {reviewer_id} on '{task['title']}'"
        return "No reviewer configured"

    if action_type == "send_notification":
        target_mode = str(cfg.get("target") or "assignee")
        recipients: set[str] = set()
        if target_mode == "member" and cfg.get("member_id"):
            recipients.add(str(cfg["member_id"]))
        elif target_mode == "project_lead" and task:
            proj = conn.execute("SELECT lead_id FROM projects WHERE id = ?", (task["project_id"],)).fetchone()
            if proj and proj["lead_id"]:
                recipients.add(proj["lead_id"])
        elif task and task.get("assignee_id"):
            recipients.add(str(task["assignee_id"]))

        msg_tpl = str(cfg.get("message") or "Automation alert triggered.")
        title_str = f"Automation: {rule['name']}"
        body_str = f"{msg_tpl}" + (f" (Task: {task['title']}, Due: {task['due_date']})" if task else "")
        for mid in recipients:
            dispatch_notification(
                conn,
                workspace_id,
                mid,
                "automation",
                title_str,
                body_str,
                link_type="task" if task else "project",
                link_id=task["id"] if task else rule.get("project_id"),
                project_id=task["project_id"] if task else rule.get("project_id"),
                actor_id=actor_id,
            )
        send_chat_alerts(conn, workspace_id, title_str, body_str)
        return f"Notified {len(recipients)} recipient(s)"

    if action_type == "create_task":
        pid = str(cfg.get("project_id") or rule.get("project_id") or "")
        if not pid and task:
            pid = str(task["project_id"])
        if not pid:
            first_p = conn.execute("SELECT id FROM projects WHERE workspace_id = ? LIMIT 1", (workspace_id,)).fetchone()
            pid = first_p["id"] if first_p else ""
        if not pid:
            return "Skipped recurring task creation: no project found"
        title = str(cfg.get("title_template") or f"Recurring: {rule['name']}").strip()[:140]
        assignee_id = str(cfg.get("assignee_id") or (task["assignee_id"] if task else "") or actor_id or "")
        if not assignee_id:
            lead = conn.execute("SELECT lead_id FROM projects WHERE id = ?", (pid,)).fetchone()
            assignee_id = lead["lead_id"] if lead else ""
        status = str(cfg.get("status") or "planned")
        priority = str(cfg.get("priority") or "medium")
        est_h = float(cfg.get("estimated_hours") or 4.0)
        offset_days = int(cfg.get("due_offset_days") or 7)
        today_d = datetime.utcnow().date()
        due_d = (today_d + timedelta(days=offset_days)).isoformat()
        tid = f"t-{uuid.uuid4().hex[:6]}"
        max_pos = conn.execute("SELECT COALESCE(MAX(position), -1) FROM tasks WHERE workspace_id = ? AND status = ?", (workspace_id, status)).fetchone()[0]
        conn.execute(
            """
            INSERT INTO tasks (id, workspace_id, project_id, title, description, status, priority, assignee_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0.0, 0, NULL, ?, 'Automation · Recurring', ?)
            """,
            (tid, workspace_id, pid, title, f"Auto-created by rule '{rule['name']}'", status, priority, assignee_id, today_d.isoformat(), due_d, est_h, max_pos + 1, now_iso),
        )
        if assignee_id:
            dispatch_notification(
                conn, workspace_id, assignee_id, "assigned",
                f"Recurring task assigned: {title}",
                f"Automation '{rule['name']}' created task '{title}' due {due_d}.",
                link_type="task", link_id=tid, project_id=pid, actor_id=actor_id,
            )
        return f"Created recurring task '{title}' ({tid})"

    return "No action taken"


def fire_automations_for_event(
    conn: sqlite3.Connection,
    workspace_id: str,
    trigger_type: str,
    task_id: str,
    context: dict | None = None,
    actor_id: str | None = None,
    depth: int = 0,
) -> list[dict]:
    task_row = conn.execute("SELECT * FROM tasks WHERE id = ? AND workspace_id = ?", (task_id, workspace_id)).fetchone()
    if not task_row:
        return []
    task = dict(task_row)
    rules = conn.execute(
        """
        SELECT * FROM automation_rules
        WHERE workspace_id = ? AND enabled = 1 AND trigger_type = ?
          AND (project_id IS NULL OR project_id = '' OR project_id = ?)
        """,
        (workspace_id, trigger_type, task["project_id"]),
    ).fetchall()

    executed: list[dict] = []
    ctx = context or {}
    for r in rules:
        rule = dict(r)
        try:
            tcfg = json.loads(rule.get("trigger_config_json") or "{}")
        except Exception:
            tcfg = {}

        if trigger_type == "status_changed":
            expected_to = str(tcfg.get("to_status") or "").strip()
            if expected_to and ctx.get("to_status") != expected_to:
                continue

        detail = _execute_rule_action(conn, workspace_id, rule, task, actor_id=actor_id, depth=depth)
        _record_run(conn, workspace_id, rule["id"], task["id"], "success", detail)
        executed.append({"rule_id": rule["id"], "rule_name": rule["name"], "detail": detail})
        # Refresh task in case action mutated it
        task_row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if task_row:
            task = dict(task_row)
    return executed


def run_scheduled_automations(
    conn: sqlite3.Connection,
    workspace_id: str,
    reference_date: str | None = None,
    actor_id: str | None = None,
) -> list[dict]:
    today_str = reference_date or datetime.utcnow().strftime("%Y-%m-%d")
    results: list[dict] = []

    # 1. Overdue task rules
    overdue_rules = conn.execute(
        "SELECT * FROM automation_rules WHERE workspace_id = ? AND enabled = 1 AND trigger_type = 'task_overdue'",
        (workspace_id,),
    ).fetchall()
    for r in overdue_rules:
        rule = dict(r)
        sql = """
            SELECT * FROM tasks
            WHERE workspace_id = ? AND status NOT IN ('completed', 'cancelled') AND due_date < ?
        """
        params: list[object] = [workspace_id, today_str]
        if rule.get("project_id"):
            sql += " AND project_id = ?"
            params.append(rule["project_id"])
        for t in conn.execute(sql, tuple(params)).fetchall():
            task = dict(t)
            already = conn.execute(
                "SELECT id FROM automation_runs WHERE rule_id = ? AND task_id = ? AND substr(created_at, 1, 10) = ?",
                (rule["id"], task["id"], today_str),
            ).fetchone()
            if already:
                continue
            detail = _execute_rule_action(conn, workspace_id, rule, task, actor_id=actor_id)
            _record_run(conn, workspace_id, rule["id"], task["id"], "success", detail)
            results.append({"rule_id": rule["id"], "task_id": task["id"], "detail": detail})

    # 2. Recurring schedule rules
    rec_rules = conn.execute(
        "SELECT * FROM automation_rules WHERE workspace_id = ? AND enabled = 1 AND trigger_type = 'recurring_schedule'",
        (workspace_id,),
    ).fetchall()
    for r in rec_rules:
        rule = dict(r)
        try:
            tcfg = json.loads(rule.get("trigger_config_json") or "{}")
        except Exception:
            tcfg = {}
        next_run = str(tcfg.get("next_run_date") or today_str)
        if next_run <= today_str:
            detail = _execute_rule_action(conn, workspace_id, rule, None, actor_id=actor_id)
            cadence = str(tcfg.get("cadence") or "weekly").lower()
            delta_days = 1 if cadence == "daily" else (30 if cadence == "monthly" else 7)
            try:
                base_d = datetime.strptime(today_str, "%Y-%m-%d").date()
            except ValueError:
                base_d = datetime.utcnow().date()
            tcfg["next_run_date"] = (base_d + timedelta(days=delta_days)).isoformat()
            conn.execute(
                "UPDATE automation_rules SET trigger_config_json = ? WHERE id = ?",
                (json.dumps(tcfg), rule["id"]),
            )
            _record_run(conn, workspace_id, rule["id"], None, "success", detail)
            results.append({"rule_id": rule["id"], "detail": detail})

    return results
