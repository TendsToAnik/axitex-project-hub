"""Custom fields and project workflows (statuses, allowed transitions, required fields)."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime

DEFAULT_WORKFLOW_STATUSES = [
    {"key": "backlog", "label": "Backlog", "hint": "Queued scope", "color": "#78716C", "category": "open"},
    {"key": "planned", "label": "Planned", "hint": "Ready for sprint", "color": "#57534E", "category": "open"},
    {"key": "in_progress", "label": "In Progress", "hint": "Active delivery", "color": "#E66A1F", "category": "in_progress"},
    {"key": "in_review", "label": "In Review", "hint": "QA & sign-off", "color": "#8B1E20", "category": "review"},
    {"key": "completed", "label": "Completed", "hint": "Shipped", "color": "#15803D", "category": "done"},
]

STANDARD_FIELD_LABELS = {
    "description": "Description",
    "assignee_id": "Assignee",
    "reviewer_id": "Reviewer",
    "due_date": "Due Date",
    "start_date": "Start Date",
    "estimated_hours": "Estimated Hours",
    "priority": "Priority",
    "tags": "Tags",
}

VALID_CUSTOM_FIELD_TYPES = {"text", "number", "date", "dropdown"}


def slugify_key(name: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return cleaned[:40] or f"field_{uuid.uuid4().hex[:6]}"


def get_project_workflow(conn: sqlite3.Connection, project_id: str, workspace_id: str | None = None) -> dict:
    row = conn.execute(
        "SELECT * FROM project_workflows WHERE project_id = ?",
        (project_id,),
    ).fetchone()
    if not row:
        return {
            "project_id": project_id,
            "workspace_id": workspace_id or "",
            "statuses": list(DEFAULT_WORKFLOW_STATUSES),
            "transitions": {},
            "required_fields": {},
            "is_custom": False,
        }
    try:
        statuses = json.loads(row["statuses_json"] or "[]")
    except Exception:
        statuses = []
    if not isinstance(statuses, list) or not statuses:
        statuses = list(DEFAULT_WORKFLOW_STATUSES)
    try:
        transitions = json.loads(row["transitions_json"] or "{}")
    except Exception:
        transitions = {}
    if not isinstance(transitions, dict):
        transitions = {}
    try:
        required_fields = json.loads(row["required_fields_json"] or "{}")
    except Exception:
        required_fields = {}
    if not isinstance(required_fields, dict):
        required_fields = {}
    return {
        "project_id": project_id,
        "workspace_id": row["workspace_id"],
        "statuses": statuses,
        "transitions": transitions,
        "required_fields": required_fields,
        "is_custom": True,
        "updated_at": row["updated_at"],
    }


def get_project_custom_fields(conn: sqlite3.Connection, project_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM custom_fields WHERE project_id = ? ORDER BY position ASC, created_at ASC",
        (project_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["options"] = json.loads(d.get("options_json") or "[]")
        except Exception:
            d["options"] = []
        d["required"] = bool(d.get("required"))
        out.append(d)
    return out


def validate_custom_values(
    conn: sqlite3.Connection,
    project_id: str,
    raw_values: dict | str | None,
    existing_values_json: str | None = None,
    enforce_always_required: bool = False,
) -> tuple[dict, str | None]:
    """Merge and validate custom field values for a task."""
    merged: dict = {}
    if existing_values_json:
        try:
            prev = json.loads(existing_values_json)
            if isinstance(prev, dict):
                merged.update(prev)
        except Exception:
            pass
    if isinstance(raw_values, str):
        try:
            raw_values = json.loads(raw_values)
        except Exception:
            return merged, "custom_values must be a valid JSON object."
    if isinstance(raw_values, dict):
        for k, v in raw_values.items():
            merged[str(k)] = v

    fields = get_project_custom_fields(conn, project_id)
    field_by_key = {f["field_key"]: f for f in fields}

    for fkey, val in list(merged.items()):
        fdef = field_by_key.get(fkey)
        if not fdef:
            continue
        if val is None or val == "":
            continue
        ftype = fdef["field_type"]
        if ftype == "number":
            try:
                merged[fkey] = float(val) if "." in str(val) else int(val)
            except (TypeError, ValueError):
                return merged, f"Custom field '{fdef['name']}' must be a valid number."
        elif ftype == "date":
            s = str(val).strip()
            if len(s) != 10:
                return merged, f"Custom field '{fdef['name']}' must be a YYYY-MM-DD date."
            try:
                datetime.strptime(s, "%Y-%m-%d")
                merged[fkey] = s
            except ValueError:
                return merged, f"Custom field '{fdef['name']}' must be a valid YYYY-MM-DD date."
        elif ftype == "dropdown":
            opts = [str(o) for o in fdef.get("options") or []]
            if opts and str(val) not in opts:
                return merged, f"Custom field '{fdef['name']}' must be one of: {', '.join(opts)}."
            merged[fkey] = str(val)
        else:
            merged[fkey] = str(val)[:500]

    if enforce_always_required:
        for fdef in fields:
            if fdef["required"]:
                v = merged.get(fdef["field_key"])
                if v is None or str(v).strip() == "":
                    return merged, f"Required custom field '{fdef['name']}' cannot be empty."

    return merged, None


def validate_workflow_transition_and_requirements(
    conn: sqlite3.Connection,
    project_id: str,
    from_status: str | None,
    to_status: str,
    candidate_task: dict,
    custom_values: dict,
) -> str | None:
    """Validate status existence, allowed transitions, and required fields for target status."""
    wf = get_project_workflow(conn, project_id)
    valid_keys = {s["key"] for s in wf["statuses"]} | {"cancelled"}
    if to_status not in valid_keys:
        return f"Status '{to_status}' is not defined in this project's workflow."

    transitions = wf.get("transitions") or {}
    if from_status and from_status != to_status and from_status in transitions:
        allowed_targets = transitions.get(from_status)
        if isinstance(allowed_targets, list) and to_status not in allowed_targets:
            allowed_str = ", ".join(allowed_targets) if allowed_targets else "none"
            return f"Workflow blocks transition from '{from_status}' to '{to_status}' (allowed: {allowed_str})."

    req_map = wf.get("required_fields") or {}
    req_keys = req_map.get(to_status) or []
    if isinstance(req_keys, list) and req_keys:
        cf_map = {f["field_key"]: f["name"] for f in get_project_custom_fields(conn, project_id)}
        missing: list[str] = []
        for rkey in req_keys:
            if rkey in cf_map:
                val = custom_values.get(rkey)
                if val is None or str(val).strip() == "":
                    missing.append(cf_map[rkey])
            elif rkey in candidate_task:
                val = candidate_task.get(rkey)
                if val is None or str(val).strip() == "" or (rkey == "estimated_hours" and float(val or 0) <= 0 and not candidate_task.get("is_milestone")):
                    missing.append(STANDARD_FIELD_LABELS.get(rkey, rkey))
            else:
                val = custom_values.get(rkey)
                if val is None or str(val).strip() == "":
                    missing.append(STANDARD_FIELD_LABELS.get(rkey, rkey))
        if missing:
            return f"Cannot move task to '{to_status}'. Missing required field(s): {', '.join(missing)}."

    return None


def upsert_project_workflow(
    conn: sqlite3.Connection,
    workspace_id: str,
    project_id: str,
    statuses: list[dict],
    transitions: dict,
    required_fields: dict,
) -> dict:
    clean_statuses = []
    seen_keys = set()
    for st in statuses:
        if not isinstance(st, dict):
            continue
        key = slugify_key(str(st.get("key") or st.get("label") or ""))
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)
        clean_statuses.append(
            {
                "key": key,
                "label": str(st.get("label") or key.replace("_", " ").title()).strip()[:40],
                "hint": str(st.get("hint") or "").strip()[:60],
                "color": str(st.get("color") or "#8B1E20").strip()[:20],
                "category": str(st.get("category") or "open").strip().lower(),
            }
        )
    if not clean_statuses:
        clean_statuses = list(DEFAULT_WORKFLOW_STATUSES)

    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO project_workflows (project_id, workspace_id, statuses_json, transitions_json, required_fields_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(project_id) DO UPDATE SET
            workspace_id = excluded.workspace_id,
            statuses_json = excluded.statuses_json,
            transitions_json = excluded.transitions_json,
            required_fields_json = excluded.required_fields_json,
            updated_at = excluded.updated_at
        """,
        (
            project_id,
            workspace_id,
            json.dumps(clean_statuses),
            json.dumps(transitions if isinstance(transitions, dict) else {}),
            json.dumps(required_fields if isinstance(required_fields, dict) else {}),
            now_iso,
        ),
    )
    return get_project_workflow(conn, project_id, workspace_id)
