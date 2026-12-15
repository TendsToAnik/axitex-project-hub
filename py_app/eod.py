"""Project end-of-day updates, daily reminders, summaries, and feed export."""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import sqlite3
import threading
import uuid
from datetime import date, datetime, timezone

from py_app.mail_service import _send_smtp_or_outbox
from py_app.notifications import dispatch_notification

LOGGER = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _project_members(conn: sqlite3.Connection, workspace_id: str, project_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT DISTINCT tm.id, tm.name, tm.email
        FROM team_members tm
        JOIN workspace_members wm ON wm.member_id = tm.id AND wm.workspace_id = ?
        JOIN projects p ON p.id = ? AND p.workspace_id = ?
        LEFT JOIN project_members pm ON pm.project_id = p.id AND pm.member_id = tm.id
        WHERE tm.is_active = 1 AND (pm.member_id IS NOT NULL OR p.lead_id = tm.id)
        ORDER BY tm.name COLLATE NOCASE
        """,
        (workspace_id, project_id, workspace_id),
    ).fetchall()
    return [dict(row) for row in rows]


def get_project_eod_feed(
    conn: sqlite3.Connection,
    workspace_id: str,
    project_id: str,
    update_date: str,
    current_user_id: str,
    can_manage: bool,
    member_id: str = "all",
    search: str = "",
) -> dict:
    rows = conn.execute(
        """
        SELECT e.*, tm.name AS author_name
        FROM eod_updates e
        JOIN team_members tm ON tm.id = e.author_id
        WHERE e.workspace_id = ? AND e.project_id = ? AND e.update_date = ?
        ORDER BY e.created_at DESC, tm.name COLLATE NOCASE
        """,
        (workspace_id, project_id, update_date),
    ).fetchall()

    entries = []
    linked_ids: set[str] = set()
    for row in rows:
        entry = dict(row)
        task_ids = json.loads(entry.pop("linked_task_ids_json") or "[]")
        if not isinstance(task_ids, list) or not all(isinstance(task_id, str) for task_id in task_ids):
            raise ValueError(f"Invalid linked task data in EOD update {entry['id']}.")
        entry["linked_task_ids"] = task_ids
        linked_ids.update(task_ids)
        entries.append(entry)

    task_map: dict[str, str] = {}
    if linked_ids:
        task_rows = conn.execute(
            f"SELECT id, title FROM tasks WHERE workspace_id = ? AND project_id = ? AND id IN ({','.join('?' for _ in linked_ids)})",
            (workspace_id, project_id, *sorted(linked_ids)),
        ).fetchall()
        task_map = {row["id"]: row["title"] for row in task_rows}
    for entry in entries:
        entry["linked_tasks"] = [
            {"id": task_id, "title": task_map.get(task_id, task_id)}
            for task_id in entry["linked_task_ids"]
        ]

    current_user_entry = next(
        (entry for entry in entries if entry["author_id"] == current_user_id),
        None,
    )
    query = search.strip().casefold()
    if member_id and member_id != "all":
        entries = [entry for entry in entries if entry["author_id"] == member_id]
    if query:
        entries = [
            entry for entry in entries
            if query in " ".join(
                [
                    entry["author_name"],
                    entry["done_today"],
                    entry["blockers"],
                    entry["plan_tomorrow"],
                    *(task["title"] for task in entry["linked_tasks"]),
                ]
            ).casefold()
        ]

    members = _project_members(conn, workspace_id, project_id)
    submitted_ids = {
        row["author_id"]
        for row in conn.execute(
            "SELECT author_id FROM eod_updates WHERE workspace_id = ? AND project_id = ? AND update_date = ?",
            (workspace_id, project_id, update_date),
        ).fetchall()
    }
    return {
        "project_id": project_id,
        "date": update_date,
        "entries": entries,
        "current_user_entry": current_user_entry,
        "can_manage": can_manage,
        "members": [
            {
                "id": member["id"],
                "name": member["name"],
                "submitted": member["id"] in submitted_ids,
            }
            for member in members
        ] if can_manage else [],
    }


def save_eod_update(
    conn: sqlite3.Connection,
    workspace_id: str,
    project_id: str,
    author_id: str,
    update_date: str,
    done_today: str,
    blockers: str | None,
    plan_tomorrow: str,
    linked_task_ids: object,
    now_iso: str,
) -> dict:
    if not isinstance(done_today, str) or not isinstance(plan_tomorrow, str):
        raise ValueError("'done_today' and 'plan_tomorrow' must be text.")
    if blockers is not None and not isinstance(blockers, str):
        raise ValueError("'blockers' must be text.")
    done_text = str(done_today or "").strip()
    blockers_text = str(blockers or "").strip()
    plan_text = str(plan_tomorrow or "").strip()
    if not done_text or not plan_text:
        raise ValueError("Both 'done today' and 'plan for tomorrow' are required.")
    if len(done_text) > 4000 or len(blockers_text) > 4000 or len(plan_text) > 4000:
        raise ValueError("EOD update fields must be 4,000 characters or fewer.")
    if not isinstance(linked_task_ids, list) or len(linked_task_ids) > 100:
        raise ValueError("linked_task_ids must be a list of at most 100 task IDs.")
    task_ids = list(dict.fromkeys(str(task_id).strip() for task_id in linked_task_ids if str(task_id).strip()))
    if any(len(task_id) > 100 for task_id in task_ids):
        raise ValueError("Linked task IDs are invalid.")
    if task_ids:
        placeholders = ",".join("?" for _ in task_ids)
        valid = {
            row["id"]
            for row in conn.execute(
                f"SELECT id FROM tasks WHERE workspace_id = ? AND project_id = ? AND id IN ({placeholders})",
                (workspace_id, project_id, *task_ids),
            ).fetchall()
        }
        if valid != set(task_ids):
            raise ValueError("Every linked task must belong to this project.")

    timesheet_hours = conn.execute(
        """
        SELECT COALESCE(SUM(hours), 0)
        FROM timesheets
        WHERE workspace_id = ? AND project_id = ? AND member_id = ? AND work_date = ?
        """,
        (workspace_id, project_id, author_id, update_date),
    ).fetchone()[0]
    update_id = f"eod-{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO eod_updates
        (id, workspace_id, project_id, author_id, update_date, done_today, blockers,
         plan_tomorrow, linked_task_ids_json, timesheet_hours, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(workspace_id, project_id, author_id, update_date) DO UPDATE SET
            done_today = excluded.done_today,
            blockers = excluded.blockers,
            plan_tomorrow = excluded.plan_tomorrow,
            linked_task_ids_json = excluded.linked_task_ids_json,
            timesheet_hours = excluded.timesheet_hours,
            updated_at = excluded.updated_at
        """,
        (
            update_id,
            workspace_id,
            project_id,
            author_id,
            update_date,
            done_text,
            blockers_text,
            plan_text,
            json.dumps(task_ids, separators=(",", ":")),
            round(float(timesheet_hours or 0), 1),
            now_iso,
            now_iso,
        ),
    )
    row = conn.execute(
        "SELECT * FROM eod_updates WHERE workspace_id = ? AND project_id = ? AND author_id = ? AND update_date = ?",
        (workspace_id, project_id, author_id, update_date),
    ).fetchone()
    if not row:
        raise RuntimeError("EOD update was not persisted.")
    return dict(row)


def export_eod_csv(feed: dict) -> bytes:
    def safe_cell(value: object) -> str:
        text = str(value or "")
        if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + text
        return text

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        ["Date", "Author", "Done Today", "Blockers", "Plan for Tomorrow", "Linked Tasks", "Timesheet Hours"]
    )
    for entry in feed["entries"]:
        linked_tasks = "; ".join(task["title"] for task in entry["linked_tasks"])
        writer.writerow(
            [
                safe_cell(entry["update_date"]),
                safe_cell(entry["author_name"]),
                safe_cell(entry["done_today"]),
                safe_cell(entry["blockers"]),
                safe_cell(entry["plan_tomorrow"]),
                safe_cell(linked_tasks),
                f"{float(entry['timesheet_hours']):.1f}",
            ]
        )
    return output.getvalue().encode("utf-8-sig")


def _already_ran(
    conn: sqlite3.Connection, workspace_id: str, project_id: str, run_date: str, job_type: str
) -> bool:
    return conn.execute(
        """
        SELECT 1 FROM eod_job_runs
        WHERE workspace_id = ? AND project_id = ? AND run_date = ? AND job_type = ?
        """,
        (workspace_id, project_id, run_date, job_type),
    ).fetchone() is not None


def run_eod_daily_jobs(conn: sqlite3.Connection, workspace_id: str, run_date: str | None = None) -> dict:
    """Remind non-submitters and email each project lead once for the given day."""
    day = run_date or date.today().isoformat()
    date.fromisoformat(day)
    stats = {"projects_processed": 0, "reminders_sent": 0, "emails_sent": 0, "email_failures": 0}
    projects = conn.execute(
        "SELECT * FROM projects WHERE workspace_id = ? AND archived_at IS NULL ORDER BY id",
        (workspace_id,),
    ).fetchall()
    for project in projects:
        project_id = project["id"]
        updates = conn.execute(
            """
            SELECT e.*, tm.name AS author_name
            FROM eod_updates e JOIN team_members tm ON tm.id = e.author_id
            WHERE e.workspace_id = ? AND e.project_id = ? AND e.update_date = ?
            ORDER BY tm.name COLLATE NOCASE
            """,
            (workspace_id, project_id, day),
        ).fetchall()
        submitted = {row["author_id"] for row in updates}
        members = _project_members(conn, workspace_id, project_id)

        if not _already_ran(conn, workspace_id, project_id, day, "reminder"):
            for member in members:
                if member["id"] in submitted:
                    continue
                already_notified = conn.execute(
                    """
                    SELECT 1 FROM notifications
                    WHERE workspace_id = ? AND member_id = ? AND project_id = ?
                      AND event_type = 'eod_reminder' AND body = ?
                    """,
                    (
                        workspace_id,
                        member["id"],
                        project_id,
                        f"Please submit your end-of-day update for {project['name']} ({day}).",
                    ),
                ).fetchone()
                if already_notified:
                    continue
                dispatch_notification(
                    conn,
                    workspace_id,
                    member["id"],
                    "eod_reminder",
                    f"End-of-day update due: {project['name']}",
                    f"Please submit your end-of-day update for {project['name']} ({day}).",
                    link_type="project",
                    link_id=project_id,
                    project_id=project_id,
                )
                stats["reminders_sent"] += 1
            conn.execute(
                "INSERT INTO eod_job_runs (workspace_id, project_id, run_date, job_type, created_at) VALUES (?, ?, ?, 'reminder', ?)",
                (workspace_id, project_id, day, _utc_now_iso()),
            )

        if not _already_ran(conn, workspace_id, project_id, day, "summary"):
            lead = conn.execute(
                "SELECT id, name, email FROM team_members WHERE id = ? AND is_active = 1",
                (project["lead_id"],),
            ).fetchone() if project["lead_id"] else None
            if lead and lead["email"]:
                missing = [member["name"] for member in members if member["id"] not in submitted]
                lines = [
                    f"End-of-day summary — {project['name']} ({day})",
                    f"Submitted: {len(updates)} of {len(members)} project members",
                    "Not submitted: " + (", ".join(missing) if missing else "None"),
                    "",
                ]
                for update in updates:
                    lines.extend(
                        [
                            f"{update['author_name']} — {float(update['timesheet_hours']):.1f}h",
                            f"Done today: {update['done_today']}",
                            f"Blockers: {update['blockers'] or 'None'}",
                            f"Plan for tomorrow: {update['plan_tomorrow']}",
                            "",
                        ]
                    )
                ok, _ = _send_smtp_or_outbox(
                    conn,
                    workspace_id,
                    lead["email"],
                    f"[Axitex] EOD summary — {project['name']} — {day}",
                    "\n".join(lines),
                )
                if ok:
                    stats["emails_sent"] += 1
                else:
                    stats["email_failures"] += 1
            conn.execute(
                "INSERT INTO eod_job_runs (workspace_id, project_id, run_date, job_type, created_at) VALUES (?, ?, ?, 'summary', ?)",
                (workspace_id, project_id, day, _utc_now_iso()),
            )
        stats["projects_processed"] += 1
    return stats


def start_eod_scheduler() -> tuple[threading.Thread, threading.Event]:
    """Run reminder and lead-summary jobs after the configured local hour."""
    run_hour = int(os.environ.get("AXITEX_EOD_NOTIFICATION_HOUR", "17"))
    if run_hour < 0 or run_hour > 23:
        raise ValueError("AXITEX_EOD_NOTIFICATION_HOUR must be between 0 and 23.")
    stop_event = threading.Event()

    def run() -> None:
        while not stop_event.is_set():
            now = datetime.now()
            if now.hour >= run_hour:
                try:
                    from py_app.db import get_conn

                    conn = get_conn()
                    try:
                        workspaces = conn.execute("SELECT id FROM workspaces ORDER BY id").fetchall()
                        for workspace in workspaces:
                            run_eod_daily_jobs(conn, workspace["id"], now.date().isoformat())
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                    finally:
                        conn.close()
                except Exception:
                    LOGGER.exception("Scheduled EOD reminders or summaries failed.")
            if stop_event.wait(60):
                return

    worker = threading.Thread(target=run, name="axitex-eod-scheduler", daemon=True)
    worker.start()
    return worker, stop_event
