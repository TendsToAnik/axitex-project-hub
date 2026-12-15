#!/usr/bin/env python3
"""
Estimate Ai — Free, offline, rule-based project intelligence (axitex_ai.py)

No Gemini / no API key / no credits. Pure Python + the SQLite data your app already loads.

What it does
  * Capacity      : who is free, how many hours, next 2 weeks            (admin: whole team, others: self)
  * Assignments   : which projects / tasks are assigned to whom
  * Assign        : recommends the best-fit person for unassigned work   (admin only)
  * Estimate      : Fibonacci story-point estimate -> hours -> working days -> ETA per project
  * Summary       : one-line summary per project
  * Chat UI       : render_chat_ui() returns the full chat panel (option tiles, history, compact input)

Accessible in these ways:
  1. Web API:  ask_axitex_ai(message, history, workspace_data) -> (status_code, dict)
               response dict: {reply, highlights, suggestedTasks, options}
  2. Web UI:   render_chat_ui(api_url="/api/estimate-ai") -> HTML string (put it in your page/route)
  3. Python:   from axitex_ai import ask_axitex_ai, AxitexAIClient, get_ai_status, render_chat_ui
  4. CLI:      python3 axitex_ai.py "Show available capacity"
               python3 axitex_ai.py --user anik.mandal "Estimate all projects"
               python3 axitex_ai.py --status
               python3 axitex_ai.py --export-ui estimate_ai_chat.html
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta

# --------------------------------------------------------------------------- #
# Tunable settings
# --------------------------------------------------------------------------- #
FIBONACCI = [1, 2, 3, 5, 8, 13, 21]          # allowed story points
HOURS_PER_POINT = 4.0                         # 1 story point ~= 4 working hours
PRODUCTIVE_HOURS_PER_DAY = 6.0                # focus hours per person per day
WEEKLY_HOURS = 40.0                           # full-time weekly capacity
PLANNING_WEEKS = 2                            # capacity window
DONE_STATUSES = {"done", "completed", "complete", "closed", "finished"}
ADMIN_ROLE_TYPES = {"admin", "administrator", "manager", "owner", "lead"}
PRIORITY_POINTS = {"low": 2, "medium": 3, "high": 5, "critical": 8, "urgent": 8}

MODULE_NAME = "axitex_ai.py"
MODEL_NAME = "local-rules-fibonacci"

# Option tiles shown on the welcome card (label, sub-label, icon, prompt sent to the engine)
WELCOME_TILES = [
    {"icon": "team", "title": "Team capacity", "sub": "Check availability", "prompt": "Check available team capacity."},
    {"icon": "clock", "title": "Project estimation", "sub": "Calculate working hours", "prompt": "Estimate all projects."},
    {"icon": "folder", "title": "Project overview", "sub": "Analyse all projects", "prompt": "Summarise all projects."},
    {"icon": "cal", "title": "Timeline planning", "sub": "Predict completion", "prompt": "Show timeline and ETA for all projects."},
]

# Quick-reply options returned with every answer (the UI renders them as clickable chips)
OPTIONS_ALL = [
    {"label": "Team capacity", "prompt": "Check available team capacity."},
    {"label": "Who is assigned?", "prompt": "Which projects are assigned to whom?"},
    {"label": "Estimate projects", "prompt": "Estimate all projects."},
    {"label": "Project summary", "prompt": "Summarise all projects."},
]
OPTION_ASSIGN = {"label": "Assign tasks", "prompt": "Assign unassigned tasks."}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _f(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _is_done(task: dict) -> bool:
    return str(task.get("status", "")).strip().lower() in DONE_STATUSES or _f(task.get("progress")) >= 100


def _is_admin(user: dict) -> bool:
    role_type = str(user.get("role_type", "")).strip().lower()
    return role_type in ADMIN_ROLE_TYPES or "admin" in role_type


def nearest_fibonacci(value: float) -> int:
    return min(FIBONACCI, key=lambda f: (abs(f - value), f))


def add_working_days(start: date, days: float) -> date:
    """Add whole working days (Mon-Fri) to start."""
    remaining = max(0, int(-(-days // 1)))  # ceil
    current = start
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def availability_factor(member: dict) -> float:
    """Convert the 'availability' field (number, '60%', or a word) into 0..1."""
    raw = member.get("availability")
    if raw is None or raw == "":
        return 1.0
    if isinstance(raw, (int, float)):
        return max(0.0, min(1.0, raw / 100 if raw > 1 else float(raw)))
    text = str(raw).strip().lower()
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if m:
        val = float(m.group(1))
        return max(0.0, min(1.0, val / 100 if val > 1 else val))
    if any(w in text for w in ("leave", "off", "unavailable", "out")):
        return 0.0
    if any(w in text for w in ("busy", "limited", "partial")):
        return 0.5
    return 1.0


def _greeting_word() -> str:
    h = datetime.now().hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"


# --------------------------------------------------------------------------- #
# Core analytics
# --------------------------------------------------------------------------- #
def task_points_and_hours(task: dict) -> tuple[int, float]:
    """Fibonacci points + planned hours for one task."""
    est = _f(task.get("estimated_hours"))
    if est > 0:
        points = nearest_fibonacci(est / HOURS_PER_POINT)
    else:
        points = PRIORITY_POINTS.get(str(task.get("priority", "medium")).lower(), 3)
    return points, points * HOURS_PER_POINT


def remaining_hours(task: dict) -> float:
    if _is_done(task):
        return 0.0
    _, hours = task_points_and_hours(task)
    return hours * (1 - min(100.0, max(0.0, _f(task.get("progress")))) / 100)


def member_workload(ws: dict) -> dict[str, float]:
    load: dict[str, float] = {}
    for t in ws["tasks"]:
        aid = t.get("assignee_id")
        if aid:
            load[aid] = load.get(aid, 0.0) + remaining_hours(t)
    return load


def capacity_report(ws: dict) -> list[dict]:
    load = member_workload(ws)
    rows = []
    for m in ws["team"]:
        cap = WEEKLY_HOURS * PLANNING_WEEKS * availability_factor(m)
        used = load.get(m["id"], 0.0)
        rows.append(
            {
                "id": m["id"],
                "name": m["name"],
                "role": m.get("role", ""),
                "capacity_h": round(cap, 1),
                "booked_h": round(used, 1),
                "free_h": round(max(0.0, cap - used), 1),
                "utilization": round(100 * used / cap) if cap else 100,
            }
        )
    return sorted(rows, key=lambda r: -r["free_h"])


def project_estimate(project: dict, ws: dict) -> dict:
    tasks = [t for t in ws["tasks"] if t.get("project_id") == project["id"]]
    open_tasks = [t for t in tasks if not _is_done(t)]
    total_points = sum(task_points_and_hours(t)[0] for t in tasks)
    open_points = sum(task_points_and_hours(t)[0] for t in open_tasks)
    remain_h = sum(remaining_hours(t) for t in open_tasks)

    per_person: dict[str, float] = {}
    unassigned_h = 0.0
    for t in open_tasks:
        aid = t.get("assignee_id")
        h = remaining_hours(t)
        if aid:
            per_person[aid] = per_person.get(aid, 0.0) + h
        else:
            unassigned_h += h
    people = max(len(per_person), 1)
    busiest = max(per_person.values(), default=0.0) + unassigned_h / people
    days = busiest / PRODUCTIVE_HOURS_PER_DAY if busiest else 0.0
    eta = add_working_days(date.today(), days) if remain_h else date.today()

    overdue = [
        t for t in open_tasks
        if (d := _parse_date(t.get("due_date"))) and d < date.today()
    ]
    end = _parse_date(project.get("end_date"))
    return {
        "project": project,
        "tasks_total": len(tasks),
        "tasks_open": len(open_tasks),
        "overdue": len(overdue),
        "points_total": total_points,
        "points_open": open_points,
        "remaining_h": round(remain_h, 1),
        "days": round(days, 1),
        "eta": eta,
        "late": bool(end and remain_h and eta > end),
        "unassigned": sum(1 for t in open_tasks if not t.get("assignee_id")),
        "assignees": sorted(per_person),
    }


def one_line(est: dict, names: dict[str, str]) -> str:
    p = est["project"]
    if est["tasks_open"] == 0:
        return f"{p['code']} {p['name']}: all {est['tasks_total']} tasks complete ({p.get('progress', 0)}%)."
    who = ", ".join(names.get(a) or str(a) for a in est["assignees"]) or "unassigned"
    flag = " ⚠ behind planned end date" if est["late"] else ""
    return (
        f"{p['code']} {p['name']}: {p.get('progress', 0)}% done, {est['tasks_open']} open tasks "
        f"({est['points_open']} SP), ~{est['remaining_h']}h left ≈ {est['days']} working days, "
        f"ETA {est['eta']:%d %b %Y}; team: {who}{flag}."
    )


# --------------------------------------------------------------------------- #
# Intent handling
# --------------------------------------------------------------------------- #
def _match_projects(message: str, history: list[dict] | None, ws: dict) -> list[dict]:
    def find(text: str) -> list[dict]:
        low = text.lower()
        return [
            p for p in ws["projects"]
            if str(p["code"]).lower() in low or str(p["name"]).lower() in low
        ]

    hits = find(message)
    if hits:
        return hits
    for item in reversed((history or [])[-6:]):
        if item.get("role") == "user":
            hits = find(str(item.get("content", "")))
            if hits:
                return hits
    return []


def _intent(message: str) -> str:
    low = message.lower()
    if re.search(r"\b(assign|allocate|delegate|reassign)\b|who should|who can take", low):
        return "assign"
    if re.search(r"capacity|available|availability|free|bandwidth|workload|utili[sz]ation|overload", low):
        return "capacity"
    if re.search(r"assigned|who is (working|on)|who has|whose|allocation|who.*(project|task)", low):
        return "assignments"
    if re.search(r"estimate|fibonacci|story point|how long|time period|duration|eta|timeline|hours|deadline", low):
        return "estimate"
    if re.search(r"summar|overview|status|one line|brief|recap|report", low):
        return "summary"
    return "help"


def _options_for(admin: bool) -> list[dict]:
    opts = list(OPTIONS_ALL)
    if admin:
        opts.append(OPTION_ASSIGN)
    return opts


def _handle(message: str, history: list[dict] | None, ws: dict) -> dict:
    user = ws["currentUser"]
    admin = _is_admin(user)
    names: dict[str, str] = {m["id"]: m["name"] for m in ws["team"]}
    user_id = user.get("id")
    if isinstance(user_id, str):
        names.setdefault(user_id, user["name"])
    intent = _intent(message)
    projects = _match_projects(message, history, ws)
    scope = projects or ws["projects"]
    highlights: list[str] = []
    suggested: list[dict] = []

    if intent == "capacity":
        rows = capacity_report(ws)
        if not admin:
            rows = [r for r in rows if r["id"] == user.get("id")]
        lines = [
            f"- {r['name']} ({r['role']}): {r['free_h']}h free of {r['capacity_h']}h "
            f"({r['utilization']}% booked)"
            for r in rows
        ]
        reply = f"Capacity for the next {PLANNING_WEEKS} weeks (remaining workload vs availability):\n" + "\n".join(lines)
        free = [r for r in rows if r["free_h"] >= 8]
        if free and admin:
            highlights.append(f"Most available: {free[0]['name']} ({free[0]['free_h']}h free)")
        over = [r["name"] for r in rows if r["utilization"] >= 100]
        if over:
            highlights.append("Overloaded: " + ", ".join(over))

    elif intent == "assignments":
        lines = []
        for p in scope:
            est = project_estimate(p, ws)
            who = []
            for aid in est["assignees"]:
                n = sum(1 for t in ws["tasks"] if t["project_id"] == p["id"] and t.get("assignee_id") == aid and not _is_done(t))
                who.append(f"{names.get(aid, aid)} ({n} tasks)")
            if est["unassigned"]:
                who.append(f"UNASSIGNED ({est['unassigned']} tasks)")
            lines.append(f"- {p['code']} {p['name']}: " + (", ".join(who) or "no open tasks"))
        reply = "Project assignments:\n" + "\n".join(lines)
        un = sum(project_estimate(p, ws)["unassigned"] for p in scope)
        if un:
            highlights.append(f"{un} open task(s) have no assignee — ask me to assign them.")

    elif intent == "estimate":
        lines = []
        total_h = 0.0
        for p in scope:
            est = project_estimate(p, ws)
            total_h += est["remaining_h"]
            lines.append(
                f"- {p['code']} {p['name']}: {est['points_open']} SP open "
                f"(of {est['points_total']}) → ~{est['remaining_h']}h → {est['days']} working days, "
                f"ETA {est['eta']:%d %b %Y}" + (" ⚠ later than planned end" if est["late"] else "")
            )
        reply = (
            f"Fibonacci estimate (points {FIBONACCI}, 1 SP = {HOURS_PER_POINT:g}h, "
            f"{PRODUCTIVE_HOURS_PER_DAY:g}h productive/day, Mon–Fri):\n" + "\n".join(lines)
        )
        highlights.append(f"Total remaining effort in scope: ~{round(total_h, 1)}h")

    elif intent == "assign":
        if not admin:
            reply = "Only admins can assign projects or tasks. I can still show your own workload — ask about your capacity."
        else:
            load = {r["id"]: r["free_h"] for r in capacity_report(ws)}
            lines = []
            for p in scope:
                for t in ws["tasks"]:
                    if t["project_id"] != p["id"] or _is_done(t) or t.get("assignee_id"):
                        continue
                    need = remaining_hours(t)
                    best = max(load, key=lambda k: load[k], default=None)
                    if best is None:
                        continue
                    load[best] -= need
                    lines.append(f"- {t['title']} ({p['code']}, ~{need:g}h) → {names.get(best, best)}")
                    if len(suggested) < 3:
                        suggested.append(
                            {
                                "title": t["title"],
                                "project_id": p["id"],
                                "assignee_id": best,
                                "priority": t.get("priority", "medium"),
                                "estimated_hours": need,
                                "start_date": t.get("start_date") or "",
                                "due_date": t.get("due_date") or "",
                                "tags": "ai-assigned",
                            }
                        )
            if lines:
                reply = "Recommended assignments (best free capacity first):\n" + "\n".join(lines[:10])
            else:
                reply = "No unassigned open tasks found in scope. Mention a project name/code if you want me to plan a specific one."

    elif intent == "summary":
        lines = [one_line(project_estimate(p, ws), names) for p in scope]
        reply = "\n".join(f"- {l}" for l in lines)

    else:
        reply = (
            f"{_greeting_word()}, {user['name']}! Pick an option below or type your own question:\n"
            "- \"Who has available capacity?\"\n"
            "- \"Which projects are assigned to whom?\"\n"
            "- \"Estimate project <name/code>\" (Fibonacci hours & time period)\n"
            "- \"Assign unassigned tasks\" (admin)\n"
            "- \"Summarise all projects\""
        )

    # always end project-level answers with one-line summaries when scope is narrow
    if intent in ("estimate", "assignments") and projects and len(projects) <= 3:
        summary = [one_line(project_estimate(p, ws), names) for p in projects]
        highlights = summary + highlights

    return {
        "reply": reply,
        "highlights": highlights,
        "suggestedTasks": suggested,
        "options": _options_for(admin),
    }


# --------------------------------------------------------------------------- #
# Public API (same signatures as before)
# --------------------------------------------------------------------------- #
def get_ai_status() -> dict:
    return {
        "module": MODULE_NAME,
        "model": MODEL_NAME,
        "configured": True,
        "runtime": f"Python {sys.version.split()[0]}",
    }


class AxitexAIClient:
    """Axitex Software offline project intelligence engine."""

    def __init__(self, model: str = MODEL_NAME) -> None:
        self.model = model

    def ask(self, message: str, history: list[dict] | None, workspace_data: dict) -> tuple[int, dict]:
        if not (message or "").strip():
            return 400, {"error": "Please type a question."}
        try:
            return 200, _handle(message.strip(), history, workspace_data)
        except Exception as exc:  # keep the web app alive
            return 500, {"error": f"Estimate Ai failed: {exc}"}


_DEFAULT_CLIENT = AxitexAIClient()


def ask_axitex_ai(message: str, history: list[dict] | None, workspace_data: dict) -> tuple[int, dict]:
    """Primary entry point used by app.py and py_app/ai_service.py."""
    return _DEFAULT_CLIENT.ask(message, history, workspace_data)


# --------------------------------------------------------------------------- #
# Chat UI  (option tiles + chat history + compact input)
# --------------------------------------------------------------------------- #
_CHAT_UI_TEMPLATE = r"""
<style>
  .eai{--maroon:#8b1a1f;--maroon-d:#6f1418;--line:#e5e2e0;--bg:#faf8f7;--ink:#161616;--mute:#6b6b6b;
    font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);
    display:flex;height:calc(100vh - 150px);min-height:460px;background:#fff;border:1px solid var(--line);
    border-radius:16px;overflow:hidden;position:relative}
  .eai *{box-sizing:border-box}
  .eai-side{width:260px;border-right:1px solid var(--line);background:var(--bg);display:flex;flex-direction:column;transition:margin-left .2s}
  .eai.hist-closed .eai-side{margin-left:-260px}
  .eai-side h4{margin:0;padding:14px 16px 8px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}
  .eai-newbtn{margin:12px 12px 4px;padding:9px 12px;border:1px dashed var(--maroon);color:var(--maroon);background:#fff;border-radius:10px;font-weight:600;cursor:pointer;font-size:13px}
  .eai-newbtn:hover{background:#fdf1f1}
  .eai-list{flex:1;overflow:auto;padding:0 8px 8px}
  .eai-item{display:flex;align-items:center;gap:6px;padding:8px 10px;border-radius:8px;cursor:pointer;font-size:13px}
  .eai-item:hover{background:#efeceb}.eai-item.active{background:#f6e3e3;color:var(--maroon-d);font-weight:600}
  .eai-item span{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .eai-item small{color:var(--mute);font-size:11px}
  .eai-item button{border:0;background:none;color:var(--mute);cursor:pointer;font-size:15px;line-height:1;padding:2px 4px;border-radius:4px}
  .eai-item button:hover{background:#e3dede;color:var(--maroon)}
  .eai-empty{padding:12px;font-size:12px;color:var(--mute)}
  .eai-main{flex:1;display:flex;flex-direction:column;min-width:0}
  .eai-head{display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid var(--line)}
  .eai-head .t{font-weight:700;font-size:16px;line-height:1.2}.eai-head .s{font-size:12px;color:var(--mute)}
  .eai-head .grow{flex:1}
  .eai-ghost{border:1px solid var(--line);background:#fff;border-radius:8px;padding:6px 12px;font-size:13px;cursor:pointer}
  .eai-ghost:hover{background:var(--bg)}
  .eai-msgs{flex:1;overflow:auto;padding:18px;display:flex;flex-direction:column;gap:14px;scroll-behavior:smooth}
  .eai-row{display:flex;flex-direction:column;max-width:78%}
  .eai-row.me{align-self:flex-end;align-items:flex-end}.eai-row.bot{align-self:flex-start}
  .eai-meta{font:11px ui-monospace,Menlo,monospace;color:var(--mute);margin-bottom:4px}
 .eai .eai-bubble{padding:6px 10px!important;margin:0!important;min-height:0!important;height:auto!important;text-indent:0!important;border-radius:14px;font-size:14px;line-height:1.45;white-space:pre-wrap;word-break:break-word;width:fit-content;max-width:100%;display:block}
  .me .eai-bubble{background:var(--maroon);color:#fff;border-bottom-right-radius:4px}
  .bot .eai-bubble{background:var(--bg);border:1px solid var(--line);border-bottom-left-radius:4px}
  .eai-hl{margin:8px 0 0;padding:0;list-style:none;font-size:13px;color:#333;white-space:pre-wrap}
  .eai-hl li{padding:6px 10px;background:#fff7e8;border-left:3px solid #e0a43a;border-radius:6px;margin-top:5px}
  .eai-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
  .eai-chip{border:1px solid var(--line);background:#fff;border-radius:999px;padding:5px 12px;font-size:12.5px;cursor:pointer}
  .eai-chip:hover{border-color:var(--maroon);color:var(--maroon)}
  .eai-greet{align-self:flex-start;width:min(560px,100%);border:1px solid var(--line);background:var(--bg);border-radius:16px;padding:16px}
  .eai-greet h3{margin:0 0 4px;font-size:16px;display:flex;align-items:center;gap:8px}
  .eai-greet h3 svg{color:#e8822c}
  .eai-greet p{margin:0 0 12px;font-size:14px}
  .eai-tiles{display:grid;grid-template-columns:1fr 1fr;gap:10px}
  .eai-tile{text-align:left;border:1px solid var(--line);background:#fff;border-radius:12px;padding:12px;cursor:pointer;transition:border-color .15s,box-shadow .15s,transform .15s}
  .eai-tile:hover{border-color:var(--maroon);box-shadow:0 2px 10px rgba(139,26,31,.12);transform:translateY(-1px)}
  .eai-tile svg{color:var(--maroon);display:block;margin-bottom:8px}
  .eai-tile b{display:block;font-size:15px}.eai-tile span{font-size:12.5px;color:var(--mute)}
  .eai-typing{display:inline-flex;gap:4px;padding:12px 14px}
  .eai-typing i{width:6px;height:6px;border-radius:50%;background:#b9aeae;animation:eai-b 1s infinite}
  .eai-typing i:nth-child(2){animation-delay:.15s}.eai-typing i:nth-child(3){animation-delay:.3s}
  @keyframes eai-b{0%,80%,100%{opacity:.3;transform:translateY(0)}40%{opacity:1;transform:translateY(-3px)}}
  .eai-foot{display:flex;align-items:flex-end;gap:10px;padding:10px 14px;border-top:1px solid var(--line)}
  .eai-input{flex:1;resize:none;border:1px solid var(--line);border-radius:10px;padding:9px 12px;font:inherit;font-size:14px;line-height:20px;height:40px;max-height:100px;outline:none;background:var(--bg)}
  .eai-input:focus{border-color:var(--maroon);background:#fff}
  .eai-send{height:40px;padding:0 20px;border:0;border-radius:10px;background:var(--maroon);color:#fff;font-weight:600;cursor:pointer}
  .eai-send:hover{background:var(--maroon-d)}.eai-send:disabled{opacity:.5;cursor:not-allowed}
  @media(max-width:720px){.eai-side{position:absolute;inset:0 auto 0 0;z-index:5;box-shadow:2px 0 12px rgba(0,0,0,.15)}
    .eai-row{max-width:92%}.eai-tiles{grid-template-columns:1fr}}
</style>

<div class="eai hist-closed" id="eai">
  <aside class="eai-side">
    <button class="eai-newbtn" id="eaiNew" type="button">+ New chat</button>
    <h4>History</h4>
    <div class="eai-list" id="eaiList"></div>
  </aside>
  <section class="eai-main">
    <div class="eai-head">
      <div><div class="t">Estimate Ai Co-Planner</div>
        <div class="s">Connected to your live Python SQLite projects &amp; Gantt schedules</div></div>
      <div class="grow"></div>
      <button class="eai-ghost" id="eaiHistBtn" type="button">History</button>
    </div>
    <div class="eai-msgs" id="eaiMsgs"></div>
    <form class="eai-foot" id="eaiForm" autocomplete="off">
      <textarea class="eai-input" id="eaiInput" rows="1" placeholder="Ask Estimate Ai about priorities, deadlines, or team plans…"></textarea>
      <button class="eai-send" id="eaiSend" type="submit">Send</button>
    </form>
  </section>
</div>

<script>
(() => {
  const API_URL = __API_URL__;
  const TILES = __TILES__;
  const DEFAULT_OPTIONS = __OPTIONS__;
  const STORE = "estimate_ai_chats_v1";
  const CONTEXT_MESSAGES = 8;
  const $ = id => document.getElementById(id);
  const root = $("eai"), msgs = $("eaiMsgs"), input = $("eaiInput"), sendBtn = $("eaiSend"), list = $("eaiList");

  const ICONS = {
    team:'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.5"/><path d="M17 14c2.5 0 4 1.8 4 4.5"/></svg>',
    clock:'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    folder:'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    cal:'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/></svg>',
    spark:'<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l2.2 6.3L20 10l-5.8 1.7L12 18l-2.2-6.3L4 10l5.8-1.7z"/></svg>'
  };

  let chats = [];
  try { chats = JSON.parse(localStorage.getItem(STORE) || "[]"); } catch (e) { chats = []; }
  const save = () => { try { localStorage.setItem(STORE, JSON.stringify(chats.slice(0, 30))); } catch (e) {} };
  let current = null;
  const newChat = () => { current = {id: Date.now().toString(36), title: "New chat", ts: Date.now(), messages: []}; chats.unshift(current); return current; };

  const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const hhmm = ts => new Date(ts).toLocaleTimeString([], {hour:"2-digit", minute:"2-digit", hour12:false});
  const greeting = () => { const h = new Date().getHours(); return h < 12 ? "Good morning!" : h < 17 ? "Good afternoon!" : "Good evening!"; };
  const scrollDown = () => { msgs.scrollTop = msgs.scrollHeight; };

  function renderGreeting() {
    const d = document.createElement("div");
    d.className = "eai-greet";
    d.innerHTML = `<h3>${ICONS.spark}${greeting()}</h3><p>What would you like to plan today?</p><div class="eai-tiles">` +
      TILES.map((t, i) => `<button type="button" class="eai-tile" data-i="${i}">${ICONS[t.icon] || ""}<b>${esc(t.title)}</b><span>${esc(t.sub)}</span></button>`).join("") +
      `</div>`;
    d.querySelectorAll(".eai-tile").forEach(b => b.onclick = () => send(TILES[+b.dataset.i].prompt));
    msgs.appendChild(d);
  }

  function addMsg(m, withChips) {
    const row = document.createElement("div");
    row.className = "eai-row " + (m.role === "user" ? "me" : "bot");
    let html = `<div class="eai-meta">${m.role === "user" ? "You" : "Estimate Ai"} · ${hhmm(m.ts)}</div>` +
               `<div class="eai-bubble">${esc((m.content || "").trim())}</div>`;
    if (m.highlights && m.highlights.length)
      html += `<ul class="eai-hl">${m.highlights.map(h => `<li>${esc(h)}</li>`).join("")}</ul>`;
    row.innerHTML = html;
    if (withChips && m.role !== "user") {
      const c = document.createElement("div"); c.className = "eai-chips";
      (m.options && m.options.length ? m.options : DEFAULT_OPTIONS).forEach(o => {
        const b = document.createElement("button"); b.type = "button"; b.className = "eai-chip";
        b.textContent = o.label; b.onclick = () => send(o.prompt); c.appendChild(b); });
      row.appendChild(c);
    }
    msgs.appendChild(row);
  }

  function renderChat() {
    msgs.innerHTML = "";
    if (!current || !current.messages.length) renderGreeting();
    else current.messages.forEach((m, i) => addMsg(m, i === current.messages.length - 1 && m.role === "bot"));
    scrollDown();
    renderHistory();
  }

  function renderHistory() {
    const items = chats.filter(c => c.messages.length);
    list.innerHTML = items.length ? "" : `<div class="eai-empty">No saved chats yet.</div>`;
    items.forEach(c => {
      const el = document.createElement("div");
      el.className = "eai-item" + (current && c.id === current.id ? " active" : "");
      el.innerHTML = `<span title="${esc(c.title)}">${esc(c.title)}</span><small>${new Date(c.ts).toLocaleDateString([], {day:"2-digit", month:"short"})}</small><button type="button" title="Delete" aria-label="Delete">×</button>`;
      el.onclick = () => { current = c; renderChat(); if (innerWidth < 720) root.classList.add("hist-closed"); };
      el.querySelector("button").onclick = e => { e.stopPropagation(); chats = chats.filter(x => x !== c); save();
        if (current === c) { newChat(); } renderChat(); };
      list.appendChild(el);
    });
  }

  let busy = false;
  async function send(text) {
    text = (text || "").trim();
    if (!text || busy) return;
    busy = true; sendBtn.disabled = true;
    if (!current) newChat();
    const history = current.messages.slice(-CONTEXT_MESSAGES).map(m => ({role: m.role === "bot" ? "assistant" : "user", content: m.content}));
    if (!current.messages.length) current.title = text.slice(0, 40);
    current.messages.push({role: "user", content: text, ts: Date.now()}); current.ts = Date.now();
    renderChat();

    const typing = document.createElement("div");
    typing.className = "eai-row bot";
    typing.innerHTML = `<div class="eai-bubble eai-typing"><i></i><i></i><i></i></div>`;
    msgs.appendChild(typing); scrollDown();

    let botMsg;
    try {
      const res = await fetch(API_URL, {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({message: text, history})});
      const data = await res.json().catch(() => ({}));
      botMsg = {role: "bot", ts: Date.now(),
        content: data.reply || data.error || "Sorry, I couldn't get an answer. Please try again.",
        highlights: data.highlights || [], options: data.options || []};
    } catch (e) {
      botMsg = {role: "bot", ts: Date.now(), content: "Network error. Please check the connection and try again.", highlights: [], options: []};
    }
    current.messages.push(botMsg); save();
    busy = false; sendBtn.disabled = false;
    renderChat(); input.focus();
  }

  const autosize = () => { input.style.height = "40px"; input.style.height = Math.min(input.scrollHeight, 100) + "px"; };
  input.addEventListener("input", autosize);
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("eaiForm").requestSubmit(); } });
  $("eaiForm").addEventListener("submit", e => { e.preventDefault(); const v = input.value; input.value = ""; autosize(); send(v); });
  $("eaiHistBtn").onclick = () => root.classList.toggle("hist-closed");
  $("eaiNew").onclick = () => { if (!current || current.messages.length) newChat(); renderChat(); input.focus(); };

  current = chats.find(c => c.messages.length) || newChat();
  chats = chats.filter(c => c.messages.length || c === current);
  renderChat();
})();
</script>
"""


def render_chat_ui(api_url: str = "/api/estimate-ai") -> str:
    """Return the full Estimate Ai chat panel (HTML + CSS + JS) as a string.

    api_url must be the route that reads {message, history} JSON, calls
    ask_axitex_ai(...) and returns its dict as JSON.
    """
    return (
        _CHAT_UI_TEMPLATE
        .replace("__API_URL__", json.dumps(api_url))
        .replace("__TILES__", json.dumps(WELCOME_TILES))
        .replace("__OPTIONS__", json.dumps(OPTIONS_ALL))
    )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _cli() -> int:
    parser = argparse.ArgumentParser(description="Estimate Ai CLI (offline).")
    parser.add_argument("prompt", nargs="*", help="Question for Estimate Ai")
    parser.add_argument("--user", default="abhrajyoti.sarkar", help="Axitex Login ID")
    parser.add_argument("--status", action="store_true", help="Print module status as JSON")
    parser.add_argument("--export-ui", metavar="FILE", help="Write the chat UI HTML to FILE")
    parser.add_argument("--api-url", default="/api/estimate-ai", help="API route used by the exported UI")
    args = parser.parse_args()

    if args.status:
        print(json.dumps(get_ai_status(), indent=2))
        return 0

    if args.export_ui:
        with open(args.export_ui, "w", encoding="utf-8") as fh:
            fh.write(render_chat_ui(args.api_url))
        print(f"Wrote {args.export_ui}")
        return 0

    question = " ".join(args.prompt).strip()
    if not question:
        parser.print_help()
        return 0

    from py_app.db import compute_workspace_payload, get_assigned_projects_map, get_conn, init_db, public_member

    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM team_members WHERE LOWER(login_id) = ?",
            (args.user.strip().lower(),),
        ).fetchone()
        if not row:
            print(json.dumps({"error": f"Unknown Axitex Login ID: {args.user}"}), file=sys.stderr)
            return 1
        user = public_member(row, get_assigned_projects_map(conn))
        ws_data = compute_workspace_payload(conn, user)
    finally:
        conn.close()

    code, payload = ask_axitex_ai(question, [], ws_data)
    print(payload.get("reply") or json.dumps(payload, indent=2))
    for h in payload.get("highlights", []):
        print("•", h)
    return 0 if code == 200 else 1


if __name__ == "__main__":
    raise SystemExit(_cli())