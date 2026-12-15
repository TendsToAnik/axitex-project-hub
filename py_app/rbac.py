"""Granular RBAC, multi-role hierarchy, per-project role overrides, and editable permission matrix."""

from __future__ import annotations

import sqlite3

ROLES = [
    {
        "id": "admin",
        "label": "Admin (Technology Lead)",
        "description": "Full workspace control, user credentials, permissions, and all projects.",
    },
    {
        "id": "project_manager",
        "label": "Project Manager",
        "description": "Manage assigned projects, tasks, workflows, automations, members, and reports.",
    },
    {
        "id": "approver",
        "label": "Approver (Finance)",
        "description": "Review financial budgets, approve or return timesheets, and send reports.",
    },
    {
        "id": "team_member",
        "label": "Team Member",
        "description": "Execute tasks, checklists, comments, attachments, and log personal timesheets.",
    },
    {
        "id": "read_only",
        "label": "Read-only",
        "description": "View assigned projects, tasks, comments, and dashboards without editing.",
    },
]

VALID_ROLE_IDS = {r["id"] for r in ROLES}

PERMISSION_CATALOG = [
    {"key": "project.view_all", "label": "View All Workspace Projects", "group": "Projects"},
    {"key": "project.create", "label": "Create Projects", "group": "Projects"},
    {"key": "project.edit", "label": "Edit Project Settings & Budgets", "group": "Projects"},
    {"key": "project.manage_members", "label": "Assign Project Members & Roles", "group": "Projects"},
    {"key": "task.view", "label": "View Tasks", "group": "Tasks & Delivery"},
    {"key": "task.create", "label": "Create Tasks & Subtasks", "group": "Tasks & Delivery"},
    {"key": "task.edit", "label": "Edit Tasks & Checklists", "group": "Tasks & Delivery"},
    {"key": "task.reassign", "label": "Reassign Tasks to Other Members", "group": "Tasks & Delivery"},
    {"key": "task.complete", "label": "Complete Tasks", "group": "Tasks & Delivery"},
    {"key": "task.reopen", "label": "Reopen Completed Tasks", "group": "Tasks & Delivery"},
    {"key": "task.reschedule", "label": "Reschedule Task Dates", "group": "Tasks & Delivery"},
    {"key": "task.delete", "label": "Archive/Delete Tasks & Moderate Comments", "group": "Tasks & Delivery"},
    {"key": "task.comment", "label": "Post Comments & @Mentions", "group": "Tasks & Delivery"},
    {"key": "attachment.upload", "label": "Upload File Attachments", "group": "Tasks & Delivery"},
    {"key": "timesheet.log", "label": "Log Timesheet Hours", "group": "Time & Finance"},
    {"key": "timesheet.approve", "label": "Approve, Return or Lock Timesheets", "group": "Time & Finance"},
    {"key": "budget.view", "label": "View Financial Budgets", "group": "Time & Finance"},
    {"key": "capacity.manage", "label": "Manage Capacity & Calendars", "group": "Time & Finance"},
    {"key": "workflow.manage", "label": "Manage Custom Fields & Workflows", "group": "Platform"},
    {"key": "automation.manage", "label": "Manage Automation Rules", "group": "Platform"},
    {"key": "integration.manage", "label": "Manage Integrations, Tokens & Webhooks", "group": "Platform"},
    {"key": "reports.send", "label": "Send Email Reports", "group": "Platform"},
    {"key": "audit.view", "label": "View & Export Immutable Audit Log", "group": "Administration"},
    {"key": "admin.manage_users", "label": "Create, Invite & Deactivate Users", "group": "Administration"},
    {"key": "admin.manage_roles", "label": "Edit Roles & Permission Matrix", "group": "Administration"},
    {"key": "workspace.manage", "label": "Manage Workspace Settings & Retention", "group": "Administration"},
]

ALL_PERMISSION_KEYS = [p["key"] for p in PERMISSION_CATALOG]

DEFAULT_ROLE_PERMISSIONS: dict[str, dict[str, bool]] = {
    "admin": {k: True for k in ALL_PERMISSION_KEYS},
    "project_manager": {
        "project.view_all": False,
        "project.create": True,
        "project.edit": True,
        "project.manage_members": True,
        "task.view": True,
        "task.create": True,
        "task.edit": True,
        "task.reassign": True,
        "task.complete": True,
        "task.reopen": True,
        "task.reschedule": True,
        "task.delete": True,
        "task.comment": True,
        "attachment.upload": True,
        "timesheet.log": True,
        "timesheet.approve": True,
        "budget.view": True,
        "capacity.manage": True,
        "workflow.manage": True,
        "automation.manage": True,
        "integration.manage": False,
        "reports.send": True,
        "audit.view": True,
        "admin.manage_users": False,
        "admin.manage_roles": False,
        "workspace.manage": False,
    },
    "approver": {
        "project.view_all": True,
        "project.create": False,
        "project.edit": False,
        "project.manage_members": False,
        "task.view": True,
        "task.create": False,
        "task.edit": False,
        "task.reassign": False,
        "task.complete": False,
        "task.reopen": False,
        "task.reschedule": False,
        "task.delete": False,
        "task.comment": True,
        "attachment.upload": False,
        "timesheet.log": True,
        "timesheet.approve": True,
        "budget.view": True,
        "capacity.manage": False,
        "workflow.manage": False,
        "automation.manage": False,
        "integration.manage": False,
        "reports.send": True,
        "audit.view": False,
        "admin.manage_users": False,
        "admin.manage_roles": False,
        "workspace.manage": False,
    },
    "team_member": {
        "project.view_all": False,
        "project.create": False,
        "project.edit": False,
        "project.manage_members": False,
        "task.view": True,
        "task.create": True,
        "task.edit": True,
        "task.reassign": False,
        "task.complete": True,
        "task.reopen": False,
        "task.reschedule": True,
        "task.delete": False,
        "task.comment": True,
        "attachment.upload": True,
        "timesheet.log": True,
        "timesheet.approve": False,
        "budget.view": False,
        "capacity.manage": False,
        "workflow.manage": False,
        "automation.manage": False,
        "integration.manage": False,
        "reports.send": False,
        "audit.view": False,
        "admin.manage_users": False,
        "admin.manage_roles": False,
        "workspace.manage": False,
    },
    "read_only": {
        "project.view_all": False,
        "project.create": False,
        "project.edit": False,
        "project.manage_members": False,
        "task.view": True,
        "task.create": False,
        "task.edit": False,
        "task.reassign": False,
        "task.complete": False,
        "task.reopen": False,
        "task.reschedule": False,
        "task.delete": False,
        "task.comment": False,
        "attachment.upload": False,
        "timesheet.log": False,
        "timesheet.approve": False,
        "budget.view": False,
        "capacity.manage": False,
        "workflow.manage": False,
        "automation.manage": False,
        "integration.manage": False,
        "reports.send": False,
        "audit.view": False,
        "admin.manage_users": False,
        "admin.manage_roles": False,
        "workspace.manage": False,
    },
}


def normalize_role_id(raw_role: str | None) -> str:
    val = str(raw_role or "").strip().lower()
    if val in ("employee", "member", ""):
        return "team_member"
    if val in VALID_ROLE_IDS:
        return val
    return "team_member"


def seed_role_permissions(conn: sqlite3.Connection, workspace_id: str) -> None:
    rows = []
    for role_id, perms in DEFAULT_ROLE_PERMISSIONS.items():
        for perm_key, allowed in perms.items():
            rows.append((workspace_id, role_id, perm_key, 1 if allowed else 0))
    conn.executemany(
        """
        INSERT OR IGNORE INTO role_permissions (workspace_id, role_id, permission_key, allowed)
        VALUES (?, ?, ?, ?)
        """,
        rows,
    )


def get_permission_matrix(conn: sqlite3.Connection, workspace_id: str) -> dict[str, dict[str, bool]]:
    matrix: dict[str, dict[str, bool]] = {
        role_id: dict(perms) for role_id, perms in DEFAULT_ROLE_PERMISSIONS.items()
    }
    rows = conn.execute(
        "SELECT role_id, permission_key, allowed FROM role_permissions WHERE workspace_id = ?",
        (workspace_id,),
    ).fetchall()
    for r in rows:
        rid = normalize_role_id(r["role_id"])
        pkey = r["permission_key"]
        if rid in matrix and pkey in ALL_PERMISSION_KEYS:
            matrix[rid][pkey] = bool(r["allowed"])
    # Admin always keeps admin.manage_roles so a workspace cannot lock itself out
    matrix["admin"]["admin.manage_roles"] = True
    return matrix


def get_workspace_role(conn: sqlite3.Connection, member_id: str, workspace_id: str, fallback_role_type: str | None = None) -> str:
    row = conn.execute(
        "SELECT role_id FROM workspace_members WHERE workspace_id = ? AND member_id = ?",
        (workspace_id, member_id),
    ).fetchone()
    if row and row["role_id"]:
        return normalize_role_id(row["role_id"])
    return normalize_role_id(fallback_role_type)


def get_effective_role(
    conn: sqlite3.Connection,
    user: dict,
    workspace_id: str,
    project_id: str | None = None,
) -> str:
    ws_role = normalize_role_id(user.get("workspace_role") or get_workspace_role(conn, user["id"], workspace_id, user.get("role_type")))
    if ws_role == "admin":
        return "admin"
    if project_id:
        pm = conn.execute(
            "SELECT project_role FROM project_members WHERE project_id = ? AND member_id = ?",
            (project_id, user["id"]),
        ).fetchone()
        if pm and pm["project_role"]:
            return normalize_role_id(pm["project_role"])
    return ws_role


def has_permission(
    conn: sqlite3.Connection,
    user: dict,
    permission_key: str,
    workspace_id: str,
    project_id: str | None = None,
) -> bool:
    role_id = get_effective_role(conn, user, workspace_id, project_id)
    if role_id == "admin":
        return True
    row = conn.execute(
        """
        SELECT allowed FROM role_permissions
        WHERE workspace_id = ? AND role_id = ? AND permission_key = ?
        """,
        (workspace_id, role_id, permission_key),
    ).fetchone()
    if row is not None:
        return bool(row["allowed"])
    return bool(DEFAULT_ROLE_PERMISSIONS.get(role_id, {}).get(permission_key, False))


def get_user_permissions_map(
    conn: sqlite3.Connection,
    user: dict,
    workspace_id: str,
    project_id: str | None = None,
) -> dict[str, bool]:
    role_id = get_effective_role(conn, user, workspace_id, project_id)
    matrix = get_permission_matrix(conn, workspace_id)
    return dict(matrix.get(role_id, DEFAULT_ROLE_PERMISSIONS["team_member"]))


def is_workspace_admin(conn: sqlite3.Connection, user: dict, workspace_id: str) -> bool:
    ws_role = get_workspace_role(conn, user["id"], workspace_id, user.get("role_type"))
    return ws_role == "admin"
