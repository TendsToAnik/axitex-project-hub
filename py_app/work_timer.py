"""Backend-managed work timers with overdue alerts to workspace admins.

How it works
------------
* A timer STARTS when a task that has an assignee is moved to "In Progress".
  It PAUSES when the task leaves "In Progress" (review, done, blocked...), and RESTARTS from zero if the task
  is handed to a different team member.
* The time ALLOWED for the task is its estimated_hours value (Fibonacci-sized hour estimates are recommended).
* Time USED counts working time only: Monday-Friday, WORK_HOURS_PER_DAY hours per weekday (weekends do not count).
* When the allowed time is over and progress is still BELOW 70 %, every admin gets ONE notification
  (in-app + web push + email, following each admin's notification preferences).
  The alert re-arms automatically if the estimate is raised so the task is no longer over time.

No change to the task update/create code is needed: a background sweep (every SWEEP_INTERVAL_SECONDS)
reconciles timers from the tasks table, so the timer works whatever screen or API changed the task.

Public API
----------
    run_timer_sweep(conn, workspace_id, now=None) -> list[dict]   # reconcile + alerts, returns alerts sent
    get_work_timers(conn, workspace_id, user, can_view_all, accessible_pids, project_id=None) -> dict
    start_timer_scheduler(get_conn_fn, interval=SWEEP_INTERVAL_SECONDS)   # call once at server start
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from py_app.notifications import dispatch_notification

PROGRESS_THRESHOLD = 70          # alert when time is over and progress is below this %
WARN_AT_TIME_FRACTION = 0.8      # "at risk" once 80 % of the allowed time is used
WORK_HOURS_PER_DAY = 8.0         # working hours per weekday (Mon-Fri)
SWEEP_INTERVAL_SECONDS = 60
EVENT_TYPE = "timer_overdue"

_scheduler_lock = threading.Lock()
_scheduler_started = False


# --------------------------------------------------------------------------- #
# Time helpers
# --------------------------------------------------------------------------- #

def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(value) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def working_hours_between(start: datetime, end: datetime) -> float:
    """Working hours between two UTC datetimes: Mon-Fri only, WORK_HOURS_PER_DAY spread evenly over each weekday."""
    if end <= start:
        return 0.0
    total = 0.0
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        next_day = day + timedelta(days=1)
        if day.weekday() < 5:
            seg_start = max(start, day)
            seg_end = min(end, next_day)
            if seg_end > seg_start:
                total += (seg_end - seg_start).total_seconds() / 86400.0 * WORK_HOURS_PER_DAY
        day = next_day
    return total


# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #

def ensure_timer_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS task_work_timers (
               task_id TEXT PRIMARY KEY,
               workspace_id TEXT NOT NULL,
               project_id TEXT NOT NULL,
               assignee_id TEXT,
               status TEXT NOT NULL DEFAULT 'running',     -- running | paused
               started_at TEXT NOT NULL,
               running_since TEXT,
               used_before REAL NOT NULL DEFAULT 0,        -- working hours banked before the current run
               alerted_at TEXT,
               alert_progress INTEGER,
               updated_at TEXT NOT NULL)"""
    )
    conn.execute("CREATE TABLE IF NOT EXISTS work_timer_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_twt_ws ON task_work_timers(workspace_id, status)")


def _install_time(conn, now: datetime) -> datetime:
    row = conn.execute("SELECT value FROM work_timer_meta WHERE key = 'installed_at'").fetchone()
    if row:
        parsed = _parse(row["value"])
        if parsed:
            return parsed
    conn.execute("INSERT OR REPLACE INTO work_timer_meta (key, value) VALUES ('installed_at', ?)", (_iso(now),))
    return now


# --------------------------------------------------------------------------- #
# Reconcile timers from task state
# --------------------------------------------------------------------------- #

def reconcile_timers(conn, workspace_id: str, now: datetime | None = None) -> None:
    """Start / pause / reset timers so they match the tasks table. Safe to call as often as you like."""
    now = now or _utcnow()
    ensure_timer_tables(conn)
    installed = _install_time(conn, now)
    timers = {r["task_id"]: r for r in conn.execute(
        "SELECT * FROM task_work_timers WHERE workspace_id = ?", (workspace_id,)).fetchall()}
    tasks = conn.execute(
        "SELECT id, project_id, status, assignee_id, updated_at FROM tasks WHERE workspace_id = ? AND archived_at IS NULL",
        (workspace_id,),
    ).fetchall()

    for t in tasks:
        active = t["status"] == "in_progress" and bool(t["assignee_id"])
        changed_at = min(_parse(t["updated_at"]) or now, now)
        tm = timers.get(t["id"])

        if tm is None:
            if active:
                begin = max(changed_at, installed)  # tasks already in progress when the feature is installed start now
                conn.execute(
                    """INSERT INTO task_work_timers
                       (task_id, workspace_id, project_id, assignee_id, status, started_at, running_since, used_before, updated_at)
                       VALUES (?, ?, ?, ?, 'running', ?, ?, 0, ?)""",
                    (t["id"], workspace_id, t["project_id"], t["assignee_id"], _iso(begin), _iso(begin), _iso(now)),
                )
            continue

        running_since = _parse(tm["running_since"])
        if active and tm["assignee_id"] != t["assignee_id"]:
            # Handed to someone else: the new person's clock starts from zero.
            begin = max(changed_at, installed)
            conn.execute(
                """UPDATE task_work_timers SET assignee_id = ?, project_id = ?, status = 'running', started_at = ?,
                   running_since = ?, used_before = 0, alerted_at = NULL, alert_progress = NULL, updated_at = ? WHERE task_id = ?""",
                (t["assignee_id"], t["project_id"], _iso(begin), _iso(begin), _iso(now), t["id"]),
            )
        elif active and tm["status"] == "paused":
            conn.execute(
                "UPDATE task_work_timers SET status = 'running', running_since = ?, project_id = ?, updated_at = ? WHERE task_id = ?",
                (_iso(max(changed_at, installed)), t["project_id"], _iso(now), t["id"]),
            )
        elif not active and tm["status"] == "running":
            end = max(changed_at, running_since) if running_since else now
            banked = working_hours_between(running_since, end) if running_since else 0.0
            conn.execute(
                "UPDATE task_work_timers SET status = 'paused', running_since = NULL, used_before = used_before + ?, updated_at = ? WHERE task_id = ?",
                (banked, _iso(now), t["id"]),
            )


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #

def evaluate_timer(tm, task, now: datetime | None = None) -> dict:
    """Pure function: compute used hours, health and flags for one timer row + its task row."""
    now = now or _utcnow()
    allowed = max(float(task["estimated_hours"] or 0), 0.0)
    used = float(tm["used_before"] or 0)
    running_since = _parse(tm["running_since"])
    running = tm["status"] == "running" and running_since is not None
    if running:
        used += working_hours_between(running_since, now)
    progress = int(task["progress"] or 0)
    pct_time = (used / allowed * 100.0) if allowed > 0 else 0.0

    if allowed <= 0:
        health = "no_estimate"
    elif used >= allowed and progress < PROGRESS_THRESHOLD:
        health = "overdue"
    elif used >= allowed:
        health = "time_over_ok"
    elif used >= allowed * WARN_AT_TIME_FRACTION and progress < PROGRESS_THRESHOLD:
        health = "at_risk"
    else:
        health = "on_track"
    return {
        "used_hours": round(used, 2),
        "allowed_hours": round(allowed, 2),
        "percent_time_used": round(pct_time, 1),
        "remaining_hours": round(max(allowed - used, 0.0), 2),
        "progress": progress,
        "running": running,
        "health": health,
    }


# --------------------------------------------------------------------------- #
# Sweep: reconcile + alert admins
# --------------------------------------------------------------------------- #

def _admin_ids(conn, workspace_id: str) -> list[str]:
    rows = conn.execute(
        """SELECT DISTINCT m.id FROM team_members m
           JOIN workspace_members wm ON wm.member_id = m.id AND wm.workspace_id = ?
           WHERE wm.role_id = 'admin' OR m.role_type = 'admin'""",
        (workspace_id,),
    ).fetchall()
    return [r["id"] for r in rows]


def run_timer_sweep(conn, workspace_id: str, now: datetime | None = None) -> list[dict]:
    """Reconcile timers, then notify admins once for each timer that is over time with progress under 70 %."""
    now = now or _utcnow()
    reconcile_timers(conn, workspace_id, now)
    sent: list[dict] = []
    admins = _admin_ids(conn, workspace_id)

    rows = conn.execute(
        """SELECT tm.*, t.title, t.progress, t.estimated_hours, t.status AS task_status,
                  m.name AS assignee_name, p.name AS project_name, p.code AS project_code
           FROM task_work_timers tm
           JOIN tasks t ON t.id = tm.task_id AND t.archived_at IS NULL
           LEFT JOIN team_members m ON m.id = tm.assignee_id
           LEFT JOIN projects p ON p.id = tm.project_id
           WHERE tm.workspace_id = ? AND tm.status = 'running'""",
        (workspace_id,),
    ).fetchall()

    for tm in rows:
        view = evaluate_timer(tm, tm, now)
        if view["health"] != "overdue":
            if tm["alerted_at"] and view["used_hours"] < view["allowed_hours"]:
                # Estimate was raised so the task is no longer over time: re-arm the alert.
                conn.execute("UPDATE task_work_timers SET alerted_at = NULL, alert_progress = NULL WHERE task_id = ?", (tm["task_id"],))
            continue
        if tm["alerted_at"]:
            continue  # already alerted once for this overrun

        who = tm["assignee_name"] or "the assignee"
        proj = f"{tm['project_code']} {tm['project_name']}".strip() if tm["project_name"] else "its project"
        title = f"Work timer over: {tm['title']}"
        body = (
            f"{who} has used {view['used_hours']}h of the {view['allowed_hours']}h allowed on '{tm['title']}' ({proj}), "
            f"but progress is only {view['progress']}% (below {PROGRESS_THRESHOLD}%). Please review the task."
        )
        for admin_id in admins:
            notif = dispatch_notification(
                conn, workspace_id, admin_id, EVENT_TYPE, title, body,
                link_type="task", link_id=tm["task_id"], project_id=tm["project_id"],
            )
            if notif:
                sent.append(notif)
        conn.execute(
            "UPDATE task_work_timers SET alerted_at = ?, alert_progress = ? WHERE task_id = ?",
            (_iso(now), view["progress"], tm["task_id"]),
        )
    conn.commit()
    return sent


# --------------------------------------------------------------------------- #
# Read API used by the Timers tab
# --------------------------------------------------------------------------- #

def get_work_timers(conn, workspace_id: str, user: dict, can_view_all: bool, accessible_pids, project_id: str | None = None) -> dict:
    """Timers the caller may see: everyone's if they can view all projects, otherwise only their own tasks."""
    now = _utcnow()
    reconcile_timers(conn, workspace_id, now)
    conn.commit()
    clauses = ["tm.workspace_id = ?"]
    params: list = [workspace_id]
    if project_id:
        clauses.append("tm.project_id = ?")
        params.append(project_id)
    rows = conn.execute(
        f"""SELECT tm.*, t.title, t.progress, t.estimated_hours, t.status AS task_status,
                   m.name AS assignee_name
            FROM task_work_timers tm
            JOIN tasks t ON t.id = tm.task_id AND t.archived_at IS NULL
            LEFT JOIN team_members m ON m.id = tm.assignee_id
            WHERE {' AND '.join(clauses)}
            ORDER BY CASE tm.status WHEN 'running' THEN 0 ELSE 1 END, tm.started_at DESC""",
        tuple(params),
    ).fetchall()

    out = []
    for tm in rows:
        if not can_view_all:
            if tm["project_id"] not in accessible_pids or tm["assignee_id"] != user["id"]:
                continue
        view = evaluate_timer(tm, tm, now)
        out.append({
            "task_id": tm["task_id"],
            "title": tm["title"],
            "project_id": tm["project_id"],
            "assignee_id": tm["assignee_id"],
            "assignee_name": tm["assignee_name"] or "Unassigned",
            "task_status": tm["task_status"],
            "started_at": tm["started_at"],
            "alerted_at": tm["alerted_at"],
            **view,
        })
    return {"timers": out, "scope": "all" if can_view_all else "mine", "progress_threshold": PROGRESS_THRESHOLD, "work_hours_per_day": WORK_HOURS_PER_DAY, "server_time": _iso(now)}


# --------------------------------------------------------------------------- #
# Background scheduler
# --------------------------------------------------------------------------- #

def start_timer_scheduler(get_conn_fn, interval: int = SWEEP_INTERVAL_SECONDS) -> None:
    """Start the daemon thread that runs the sweep for every workspace. Idempotent."""
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True

    def loop() -> None:
        stop = threading.Event()

        def sweep_all_workspaces() -> None:
            conn = None
            try:
                conn = get_conn_fn()
                for ws in conn.execute("SELECT id FROM workspaces").fetchall():
                    try:
                        run_timer_sweep(conn, ws["id"])
                    except Exception as exc:  # keep the scheduler alive whatever happens
                        print(f"[work_timer] sweep failed for {ws['id']}: {exc}", flush=True)
            except Exception as exc:
                print(f"[work_timer] scheduler error: {exc}", flush=True)
            finally:
                if conn is not None:
                    conn.close()

        sweep_all_workspaces()
        while not stop.wait(interval):
            sweep_all_workspaces()

    threading.Thread(target=loop, name="work-timer-sweep", daemon=True).start()
