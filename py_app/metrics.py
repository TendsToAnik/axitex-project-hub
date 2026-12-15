"""Pure, deterministic progress, timesheet reconciliation, rolling capacity, and forecast math."""

from __future__ import annotations

from datetime import date, timedelta


def parse_work_days(raw: str | None) -> set[int]:
    out: set[int] = set()
    for part in str(raw or "1,2,3,4,5").split(","):
        part = part.strip()
        if part.isdigit():
            val = int(part)
            if 1 <= val <= 7:
                out.add(val)
    return out or {1, 2, 3, 4, 5}


def alloc_hours_on_date(alloc: dict, iso_date: str, iso_weekday: int) -> float:
    if alloc["start_date"] <= iso_date <= alloc["end_date"]:
        if iso_weekday in parse_work_days(alloc.get("work_days")):
            return float(alloc.get("daily_hours") or 0.0)
    return 0.0


def span_planned_hours(alloc: dict) -> float:
    """Total planned allocation hours across an allocation's full inclusive date span."""
    try:
        s_d = date.fromisoformat(str(alloc["start_date"]))
        e_d = date.fromisoformat(str(alloc["end_date"]))
    except ValueError:
        return 0.0
    w_days = parse_work_days(alloc.get("work_days"))
    daily_h = float(alloc.get("daily_hours") or 0.0)
    total = 0.0
    cur_d = s_d
    guard = 0
    while cur_d <= e_d and guard < 400:
        if cur_d.isoweekday() in w_days:
            total += daily_h
        cur_d += timedelta(days=1)
        guard += 1
    return total


def is_task_eligible(task: dict) -> bool:
    """Cancelled and archived tasks are excluded from scope, progress, and forecasts."""
    if task.get("archived_at"):
        return False
    return str(task.get("status") or "").lower() != "cancelled"


def compute_task_rollup_progress(children: list[dict], checklist: list[dict]) -> int | None:
    """
    Compute effort-weighted parent task progress from eligible child tasks and checklist items.
    Edge cases:
      - Cancelled/archived child tasks are excluded.
      - Child tasks with estimated_hours <= 0 (or milestones with 0h) use fallback weight 1.0 so they still contribute if present.
      - Checklist items use effort_weight (fallback 1.0 if <= 0).
      - Returns None if no active children or checklist items exist.
    """
    elig_children = [c for c in children if is_task_eligible(c)]
    if not elig_children and not checklist:
        return None

    total_weight = 0.0
    total_earned = 0.0
    for ch in elig_children:
        w = float(ch.get("estimated_hours") or 0.0)
        if w <= 0:
            w = 1.0
        total_weight += w
        total_earned += (max(0.0, min(100.0, float(ch.get("progress") or 0.0))) / 100.0) * w

    for ci in checklist:
        w = float(ci.get("effort_weight") or 1.0)
        if w <= 0:
            w = 1.0
        total_weight += w
        if ci.get("is_done"):
            total_earned += w

    if total_weight <= 0:
        return 0
    return max(0, min(100, round((total_earned / total_weight) * 100)))


def compute_project_metrics(
    project: dict,
    project_tasks: list[dict],
    project_timesheets: list[dict],
    project_allocations: list[dict],
) -> dict:
    """
    Compute project progress, logged actual hours (submitted + approved only), and effort forecast.
    Edge cases:
      - Cancelled/archived tasks are excluded from total/completed counts and progress.
      - Top-level tasks are used when subtasks exist to avoid double-counting child + parent effort.
      - Tasks with estimated_hours <= 0 (including 0h milestones) do not contribute to effort-weighted denominator;
        if all eligible tasks have 0h estimate, progress falls back to unweighted task_completion_rate.
      - Draft and returned timesheets are NEVER counted in logged_hours; only submitted + approved count as actuals.
    """
    elig = [t for t in project_tasks if is_task_eligible(t)]
    cancelled_cnt = len(project_tasks) - len(elig)
    total_t = len(elig)
    completed_t = sum(1 for t in elig if t.get("status") == "completed")
    task_comp_rate = round((completed_t / total_t) * 100) if total_t else 0

    top_elig = [t for t in elig if not t.get("parent_task_id")]
    prog_source = top_elig if top_elig else elig

    weighted = [t for t in prog_source if float(t.get("estimated_hours") or 0.0) > 0]
    est_sum = sum(float(t["estimated_hours"]) for t in weighted)
    earned_est = sum((max(0.0, min(100.0, float(t.get("progress") or 0.0))) / 100.0) * float(t["estimated_hours"]) for t in weighted)
    effort_weighted_prog = round((earned_est / est_sum) * 100) if est_sum > 0 else task_comp_rate

    approved_h = round(sum(float(ts.get("hours") or 0.0) for ts in project_timesheets if ts.get("status") == "approved"), 1)
    submitted_h = round(sum(float(ts.get("hours") or 0.0) for ts in project_timesheets if ts.get("status") == "submitted"), 1)
    draft_h = round(sum(float(ts.get("hours") or 0.0) for ts in project_timesheets if ts.get("status") == "draft"), 1)
    returned_h = round(sum(float(ts.get("hours") or 0.0) for ts in project_timesheets if ts.get("status") == "returned"), 1)
    # Only submitted + approved count as actual logged hours (drafts & returned excluded)
    actual_ts = [ts for ts in project_timesheets if ts.get("status") in ("approved", "submitted")]
    total_act_h = round(approved_h + submitted_h, 1)
    task_linked_h = round(sum(float(ts.get("hours") or 0.0) for ts in actual_ts if ts.get("task_id")), 1)
    general_proj_h = round(sum(float(ts.get("hours") or 0.0) for ts in actual_ts if not ts.get("task_id")), 1)

    planned_alloc_h = round(sum(span_planned_hours(a) for a in project_allocations), 1)
    est_effort_h = round(float(project.get("budget_hours") or 0.0), 1)
    open_rem_h = round(
        sum(
            max(0.0, float(t["estimated_hours"]) * (1.0 - max(0.0, min(100.0, float(t.get("progress") or 0.0))) / 100.0))
            for t in prog_source
            if t.get("status") != "completed" and float(t.get("estimated_hours") or 0.0) > 0
        ),
        1,
    )
    remaining_effort_h = round(max(0.0, est_effort_h - total_act_h), 1)
    forecast_effort_h = round(total_act_h + open_rem_h, 1)

    return {
        "estimated_effort_hours": est_effort_h,
        "task_count": total_t,
        "cancelled_count": cancelled_cnt,
        "completed_count": completed_t,
        "milestone_count": sum(1 for t in elig if t.get("is_milestone")),
        "task_completion_rate": task_comp_rate,
        "effort_weighted_progress": effort_weighted_prog,
        "effort_weighted_numerator": round(earned_est, 1),
        "effort_weighted_denominator": round(est_sum, 1),
        "progress": effort_weighted_prog,
        "planned_hours": planned_alloc_h,
        "task_estimated_hours": round(est_sum, 1),
        "approved_actual_hours": approved_h,
        "pending_actual_hours": submitted_h,
        "draft_hours": draft_h,
        "returned_hours": returned_h,
        "logged_hours": total_act_h,
        "task_linked_actual_hours": task_linked_h,
        "general_actual_hours": general_proj_h,
        "open_remaining_hours": open_rem_h,
        "remaining_effort_hours": remaining_effort_h,
        "forecast_effort_hours": forecast_effort_h,
    }


def _member_region_code(member: dict) -> str:
    loc = str(member.get("location") or "").upper()
    tz = str(member.get("timezone") or "").upper()
    if ", IN" in loc or "KOLKATA" in tz or "INDIA" in loc:
        return "IN"
    if ", US" in loc or "AMERICA/" in tz:
        return "US"
    if "EUROPE/" in tz or ", UK" in loc or ", DE" in loc:
        return "EU"
    return "GLOBAL"


def compute_capacity_analytics(
    team: list[dict],
    projects: list[dict],
    allocations: list[dict],
    timesheets: list[dict],
    holidays: list[dict] | None = None,
    leaves: list[dict] | None = None,
    regional_calendars: list[dict] | None = None,
    reference_date: date | None = None,
) -> dict:
    """
    Rolling capacity analytics anchored to the current ISO week (Monday-Sunday)
    with regional calendars, holidays, and approved member leave subtracted from daily capacity.
    Only submitted + approved timesheets count toward actuals.
    """
    today = reference_date or date.today()
    window_start = today - timedelta(days=today.weekday())  # Rolling Monday of current week
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    cal_workdays_by_region: dict[str, set[int]] = {}
    for cal in (regional_calendars or []):
        cal_workdays_by_region[str(cal.get("region_code") or "GLOBAL").upper()] = parse_work_days(cal.get("work_days"))

    holiday_dates_by_region: dict[str, dict[str, str]] = {}
    for h in (holidays or []):
        reg = str(h.get("region_code") or "GLOBAL").upper()
        holiday_dates_by_region.setdefault(reg, {})[str(h.get("holiday_date"))] = str(h.get("name") or "Holiday")

    leaves_by_member: dict[str, list[dict]] = {}
    for lv in (leaves or []):
        if str(lv.get("status") or "approved").lower() == "approved":
            leaves_by_member.setdefault(str(lv.get("member_id")), []).append(lv)

    def _member_daily_capacity(member: dict, iso_d: str, wd: int) -> tuple[float, str | None]:
        reg = str(member.get("region_code") or _member_region_code(member)).upper()
        workdays = cal_workdays_by_region.get(reg) or {1, 2, 3, 4, 5}
        if wd not in workdays:
            return 0.0, None
        weekly_cap = float(member.get("capacity_hours") or 40.0)
        base_daily = round(weekly_cap / max(1, len(workdays)), 2)

        # Check regional or GLOBAL holiday
        hol_name = holiday_dates_by_region.get(reg, {}).get(iso_d) or holiday_dates_by_region.get("GLOBAL", {}).get(iso_d)
        if hol_name:
            return 0.0, f"Holiday: {hol_name}"

        # Subtract approved leave
        leave_h = 0.0
        leave_note = None
        for lv in leaves_by_member.get(str(member.get("id")), []):
            if str(lv.get("start_date")) <= iso_d <= str(lv.get("end_date")):
                leave_h += float(lv.get("hours_per_day") or base_daily)
                leave_note = f"Leave: {lv.get('leave_type') or 'PTO'}"
        return max(0.0, round(base_daily - leave_h, 2)), leave_note

    window_dates: list[dict] = []
    for i in range(7):
        d_obj = window_start + timedelta(days=i)
        wd = d_obj.isoweekday()
        window_dates.append(
            {
                "date": d_obj.isoformat(),
                "weekday": wd,
                "label": f"{day_names[wd - 1]} {d_obj.day}",
                "short": day_names[wd - 1],
                "is_workday": wd <= 5,
                "is_today": d_obj == today,
            }
        )

    proj_map = {p["id"]: p for p in projects}
    member_map = {m["id"]: m for m in team}

    actual_timesheets = [ts for ts in timesheets if ts.get("status") in ("approved", "submitted")]
    actual_by_member_date: dict[tuple[str, str], float] = {}
    actual_by_proj_member: dict[tuple[str, str], float] = {}
    actual_by_date: dict[str, float] = {}
    window_date_set = {d["date"] for d in window_dates}
    for ts in actual_timesheets:
        wd_str = str(ts.get("work_date") or "")
        hrs = float(ts.get("hours") or 0.0)
        mid = str(ts.get("member_id") or "")
        pid = str(ts.get("project_id") or "")
        if wd_str in window_date_set:
            actual_by_member_date[(mid, wd_str)] = actual_by_member_date.get((mid, wd_str), 0.0) + hrs
            actual_by_proj_member[(pid, mid)] = actual_by_proj_member.get((pid, mid), 0.0) + hrs
            actual_by_date[wd_str] = actual_by_date.get(wd_str, 0.0) + hrs

    daily_series = []
    for d in window_dates:
        iso_d = d["date"]
        wd = d["weekday"]
        cap_day = round(sum(_member_daily_capacity(m, iso_d, wd)[0] for m in team), 1)
        plan_day = round(
            sum(alloc_hours_on_date(a, iso_d, wd) for a in allocations if a["member_id"] in member_map),
            1,
        )
        act_day = round(actual_by_date.get(iso_d, 0.0), 1)
        daily_series.append(
            {
                "date": iso_d,
                "label": d["label"],
                "short": d["short"],
                "is_workday": d["is_workday"],
                "is_today": d["is_today"],
                "capacity_hours": cap_day,
                "planned_hours": plan_day,
                "actual_hours": act_day,
                "variance_hours": round(act_day - plan_day, 1),
            }
        )

    team_matrix = []
    overallocated_count = 0
    for m in team:
        mid = m["id"]
        nominal_weekly_cap = round(float(m.get("capacity_hours") or 40.0), 1)
        daily_cap = round(nominal_weekly_cap / 5.0, 2)
        m_allocs = [a for a in allocations if a["member_id"] == mid]

        days_out = []
        effective_week_cap = 0.0
        week_planned = 0.0
        week_actual = 0.0
        overbooked_days = 0
        for d in window_dates:
            iso_d = d["date"]
            wd = d["weekday"]
            day_cap, cal_note = _member_daily_capacity(m, iso_d, wd)
            effective_week_cap += day_cap
            proj_splits = []
            day_plan = 0.0
            for a in m_allocs:
                h = alloc_hours_on_date(a, iso_d, wd)
                if h > 0:
                    day_plan += h
                    p_info = proj_map.get(a["project_id"])
                    proj_splits.append(
                        {
                            "project_id": a["project_id"],
                            "project_code": p_info["code"] if p_info else a["project_id"],
                            "hours": round(h, 2),
                        }
                    )
            day_plan = round(day_plan, 1)
            day_act = round(actual_by_member_date.get((mid, iso_d), 0.0), 1)
            week_planned += day_plan
            week_actual += day_act
            is_over = day_plan > day_cap + 0.01
            if is_over:
                overbooked_days += 1
            days_out.append(
                {
                    "date": iso_d,
                    "label": d["label"],
                    "is_workday": d["is_workday"],
                    "is_today": d["is_today"],
                    "daily_capacity": day_cap,
                    "calendar_note": cal_note,
                    "planned_hours": day_plan,
                    "actual_hours": day_act,
                    "variance_hours": round(day_act - day_plan, 1),
                    "is_overbooked": is_over,
                    "projects": proj_splits,
                }
            )

        effective_week_cap = round(effective_week_cap, 1)
        week_planned = round(week_planned, 1)
        week_actual = round(week_actual, 1)
        planned_util = round((week_planned / effective_week_cap) * 100) if effective_week_cap > 0 else (100 if week_planned > 0 else 0)
        actual_util = round((week_actual / effective_week_cap) * 100) if effective_week_cap > 0 else 0
        adherence = round((week_actual / week_planned) * 100) if week_planned > 0 else None
        active_project_ids = sorted({a["project_id"] for a in m_allocs})
        if planned_util > 100 or overbooked_days > 0:
            status_label = "Over-Allocated"
            overallocated_count += 1
        elif planned_util >= 80:
            status_label = "Optimal"
        else:
            status_label = "Available"

        team_matrix.append(
            {
                "member_id": mid,
                "name": m["name"],
                "role": m["role"],
                "initials": m["initials"],
                "avatar_bg": m["avatar_bg"],
                "weekly_capacity": effective_week_cap,
                "nominal_capacity": nominal_weekly_cap,
                "daily_capacity": daily_cap,
                "project_count": len(active_project_ids),
                "planned_hours": week_planned,
                "actual_hours": week_actual,
                "variance_hours": round(week_actual - week_planned, 1),
                "planned_util_pct": planned_util,
                "actual_util_pct": actual_util,
                "adherence_pct": adherence,
                "available_hours": round(effective_week_cap - week_planned, 1),
                "overbooked_days": overbooked_days,
                "status_label": status_label,
                "days": days_out,
            }
        )

    total_cap = round(sum(m["weekly_capacity"] for m in team_matrix), 1)
    total_planned = round(sum(m["planned_hours"] for m in team_matrix), 1)
    total_actual = round(sum(m["actual_hours"] for m in team_matrix), 1)
    window_end = window_start + timedelta(days=6)
    win_label = f"{month_names[window_start.month - 1]} {window_start.day} – {month_names[window_end.month - 1]} {window_end.day}, {window_end.year}"

    overview = {
        "window_label": win_label,
        "today_date": today.isoformat(),
        "total_capacity_hours": total_cap,
        "total_planned_hours": total_planned,
        "total_actual_hours": total_actual,
        "variance_hours": round(total_actual - total_planned, 1),
        "planned_util_pct": round((total_planned / total_cap) * 100) if total_cap > 0 else 0,
        "actual_util_pct": round((total_actual / total_cap) * 100) if total_cap > 0 else 0,
        "adherence_pct": round((total_actual / total_planned) * 100) if total_planned > 0 else None,
        "available_hours": round(total_cap - total_planned, 1),
        "overallocated_members": overallocated_count,
        "multi_project_members": sum(1 for m in team_matrix if m["project_count"] >= 2),
        "daily_series": daily_series,
    }

    project_allocations = []
    for p in projects:
        pid = p["id"]
        p_allocs = [a for a in allocations if a["project_id"] == pid]
        alloc_rows = []
        proj_planned_window = 0.0
        proj_actual_window = 0.0
        seen_members: set[str] = set()
        for a in p_allocs:
            mid = a["member_id"]
            m_info = member_map.get(mid)
            win_plan = round(sum(alloc_hours_on_date(a, d["date"], d["weekday"]) for d in window_dates), 1)
            proj_planned_window += win_plan
            mem_act = 0.0
            if mid not in seen_members:
                mem_act = round(actual_by_proj_member.get((pid, mid), 0.0), 1)
                seen_members.add(mid)
                proj_actual_window += mem_act
            span_plan = span_planned_hours(a)
            alloc_rows.append(
                {
                    "id": a["id"],
                    "project_id": pid,
                    "member_id": mid,
                    "member_name": m_info["name"] if m_info else mid,
                    "member_initials": m_info["initials"] if m_info else "?",
                    "member_avatar_bg": m_info["avatar_bg"] if m_info else "#8B1E20",
                    "daily_hours": float(a["daily_hours"]),
                    "work_days": a["work_days"],
                    "start_date": a["start_date"],
                    "end_date": a["end_date"],
                    "role_label": a.get("role_label") or "",
                    "notes": a.get("notes") or "",
                    "window_planned_hours": win_plan,
                    "window_actual_hours": mem_act,
                    "window_variance_hours": round(mem_act - win_plan, 1),
                    "total_span_planned_hours": round(span_plan, 1),
                }
            )
        for (apid, amid), hrs in actual_by_proj_member.items():
            if apid == pid and amid not in seen_members:
                proj_actual_window += hrs

        proj_planned_window = round(proj_planned_window, 1)
        proj_actual_window = round(proj_actual_window, 1)
        project_allocations.append(
            {
                "project_id": pid,
                "code": p["code"],
                "name": p["name"],
                "client": p["client"],
                "color": p["color"],
                "status": p["status"],
                "budget_hours": float(p.get("budget_hours") or 0),
                "allocated_members": len({a["member_id"] for a in p_allocs}),
                "window_planned_hours": proj_planned_window,
                "window_actual_hours": proj_actual_window,
                "window_variance_hours": round(proj_actual_window - proj_planned_window, 1),
                "adherence_pct": round((proj_actual_window / proj_planned_window) * 100) if proj_planned_window > 0 else None,
                "allocations": alloc_rows,
            }
        )

    realization_ratio = (total_actual / total_planned) if total_planned > 0 else 0.85
    realization_ratio = max(0.35, min(1.25, realization_ratio))
    forecast_weeks = []
    for w_idx in range(5):
        w_start = window_start + timedelta(days=w_idx * 7)
        w_end = w_start + timedelta(days=6)
        w_days_list = [w_start + timedelta(days=k) for k in range(7)]
        w_date_strs = {d_o.isoformat() for d_o in w_days_list}

        w_cap = 0.0
        w_plan = 0.0
        w_act = 0.0
        over_members = []
        member_loads = []
        workdays_cnt = sum(1 for d_o in w_days_list if d_o.isoweekday() <= 5)

        for m in team:
            mid = m["id"]
            m_cap = round(sum(_member_daily_capacity(m, d_o.isoformat(), d_o.isoweekday())[0] for d_o in w_days_list), 1)
            m_allocs = [a for a in allocations if a["member_id"] == mid]
            m_plan = round(
                sum(alloc_hours_on_date(a, d_o.isoformat(), d_o.isoweekday()) for d_o in w_days_list for a in m_allocs),
                1,
            )
            m_act = round(
                sum(float(ts.get("hours") or 0.0) for ts in actual_timesheets if ts["member_id"] == mid and ts["work_date"] in w_date_strs),
                1,
            )
            w_cap += m_cap
            w_plan += m_plan
            w_act += m_act
            m_util = round((m_plan / m_cap) * 100) if m_cap > 0 else (100 if m_plan > 0 else 0)
            m_status = "Overbooked" if m_util > 100 else ("Balanced" if m_util >= 75 else "Available")
            if m_util > 100:
                over_members.append(m["name"])
            member_loads.append(
                {
                    "member_id": mid,
                    "name": m["name"],
                    "initials": m["initials"],
                    "avatar_bg": m["avatar_bg"],
                    "capacity_hours": m_cap,
                    "planned_hours": m_plan,
                    "actual_hours": m_act,
                    "util_pct": m_util,
                    "status": m_status,
                }
            )

        w_cap = round(w_cap, 1)
        w_plan = round(w_plan, 1)
        w_act = round(w_act, 1)
        w_util = round((w_plan / w_cap) * 100) if w_cap > 0 else 0
        proj_act = w_act if w_idx == 0 else round(w_plan * realization_ratio, 1)
        w_label = f"{month_names[w_start.month - 1]} {w_start.day} – {month_names[w_end.month - 1]} {w_end.day}"
        status_txt = "Overload Risk" if (w_util > 100 or len(over_members) > 0) else ("Balanced" if w_util >= 75 else "Bench Available")
        forecast_weeks.append(
            {
                "week_index": w_idx,
                "is_current": w_idx == 0,
                "label": w_label,
                "start_date": w_start.isoformat(),
                "end_date": w_end.isoformat(),
                "workdays": workdays_cnt,
                "capacity_hours": w_cap,
                "planned_hours": w_plan,
                "actual_hours": w_act,
                "projected_actual_hours": proj_act,
                "available_hours": round(w_cap - w_plan, 1),
                "planned_util_pct": w_util,
                "overallocated_members": over_members,
                "status": status_txt,
                "member_loads": member_loads,
            }
        )

    return {
        "window_dates": window_dates,
        "overview": overview,
        "team_matrix": team_matrix,
        "project_allocations": project_allocations,
        "forecast": {
            "realization_ratio_pct": round(realization_ratio * 100),
            "weeks": forecast_weeks,
        },
    }
