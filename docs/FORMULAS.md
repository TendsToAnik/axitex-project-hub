# Axitex Project Hub — Progress, Effort & Forecast Formulas

All metrics are computed deterministically in [`py_app/metrics.py`](../py_app/metrics.py) and tested in [`tests/test_security_and_math.py`](../tests/test_security_and_math.py).

## 1. Eligible Task Scope
A task is **eligible** (`is_task_eligible`) if and only if:
- `archived_at IS NULL`
- `status != 'cancelled'`

Cancelled and archived tasks are excluded from `total_tasks`, `completed_count`, `completion_rate`, `effort_weighted_progress`, `open_remaining_hours`, and `velocity_series`.

## 2. Parent Task Rollup (`compute_task_rollup_progress`)
When a task has eligible child subtasks or checklist items:
- Each eligible child task contributes weight `w = estimated_hours` if `estimated_hours > 0`, else fallback `1.0`, and earned `(clamp(progress, 0, 100) / 100) * w`.
- Each checklist item contributes weight `w = effort_weight` if `effort_weight > 0`, else `1.0`, and earned `w` when `is_done == 1` (otherwise `0`).
- Parent `progress = round((sum(earned) / sum(weight)) * 100)`, clamped to `[0, 100]`.
- When a task has both subtasks and top-level tasks exist on a project, project progress uses **top-level eligible tasks** so child hours are never double-counted.

## 3. Project Effort-Weighted Progress (`effort_weighted_progress`)
Let $T$ be the top-level eligible tasks in a project (or all eligible tasks if none are top-level), and $W = \{t \in T : \text{estimated\_hours}(t) > 0\}$.
- If $\sum_{t \in W} \text{estimated\_hours}(t) > 0$:
  $$\text{effort\_weighted\_progress} = \text{round}\!\left(\frac{\sum_{t \in W} (\text{progress}(t)/100) \cdot \text{estimated\_hours}(t)}{\sum_{t \in W} \text{estimated\_hours}(t)} \times 100\right)$$
- **Zero-Estimate Edge Case:** If $W = \emptyset$ (all tasks have `0` estimated hours, e.g., milestone-only projects), progress falls back to unweighted `task_completion_rate = round((completed_count / task_count) * 100)` (or `0` when `task_count == 0`).

## 4. Milestones (`is_milestone == 1`)
- Milestones represent zero-duration target dates (`estimated_hours = 0`).
- They count toward `milestone_count` and `task_completion_rate`, have `0` weight in `effort_weighted_progress` when `estimated_hours == 0`, and contribute `0` to `open_remaining_hours`.

## 5. Timesheet Actuals (`logged_hours`)
- **Draft & Returned Exclusion:** Timesheets in `draft` or `returned` status are **excluded** from `logged_hours`, `task.logged_hours`, `utilization`, and `forecast_effort_hours`. They are reported separately as `draft_hours` and `returned_hours`.
- Only `submitted` (`pending_actual_hours`) and `approved` (`approved_actual_hours`) entries count as logged actuals:
  $$\text{logged\_hours} = \text{approved\_actual\_hours} + \text{pending\_actual\_hours}$$

## 6. Forecast Scope (`forecast_effort_hours` & 5-Week Capacity Forecast)
- **Open Remaining Hours:** For top-level eligible tasks with `status != 'completed'` and `estimated_hours > 0`:
  $$\text{open\_remaining\_hours} = \sum \max\!\left(0,\; \text{estimated\_hours} \cdot \left(1 - \frac{\text{progress}}{100}\right)\right)$$
- **Project Forecast Effort:**
  $$\text{forecast\_effort\_hours} = \text{logged\_hours} + \text{open\_remaining\_hours}$$
- **5-Week Forward Capacity Realization Ratio:**
  $$\text{realization\_ratio} = \text{clamp}\!\left(\frac{\text{total\_actual}}{\text{total\_planned}},\; 0.35,\; 1.25\right) \quad (\text{default } 0.85 \text{ when } \text{total\_planned} = 0)$$
- **Regional Calendars, Holidays & Approved Leave:** Daily member capacity is computed over the rolling Monday–Sunday week anchored to `date.today()`. Regional holidays (`0h`) and approved `member_leaves` hours are subtracted before calculating `planned_util_pct` and `Over-Allocated` flags.
