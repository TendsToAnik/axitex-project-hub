"""SQLite persistence, multi-tenant workspaces, RBAC scoping, indexes, rollups, and analytics."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import uuid
from datetime import date, datetime, timedelta, timezone

from py_app.audit import get_retention_policy
from py_app.auth import get_env_admin_password, is_demo_seed_enabled
from py_app.metrics import (
    compute_capacity_analytics,
    compute_project_metrics,
    compute_task_rollup_progress,
    is_task_eligible,
)
from py_app.rbac import (
    PERMISSION_CATALOG,
    ROLES,
    get_permission_matrix,
    get_user_permissions_map,
    get_workspace_role,
    has_permission,
    normalize_role_id,
    seed_role_permissions,
)
from py_app.workflows import (
    DEFAULT_WORKFLOW_STATUSES,
    get_project_custom_fields,
    get_project_workflow,
)


def _resolve_db_path() -> str:
    env_path = os.environ.get("AXITEX_DB_PATH", "").strip()
    if env_path:
        return env_path
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidate = os.path.join(root_dir, "axitex_pm.db")
    if os.access(root_dir, os.W_OK):
        return candidate
    return "/tmp/axitex_pm.db"


DB_PATH = _resolve_db_path()
SCHEMA_VERSION = "6.0-twilio-password-recovery"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]


def _ensure_column(cur: sqlite3.Cursor, table: str, col_name: str, col_def: str) -> None:
    cols = {r["name"] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if col_name not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def _create_extension_tables_and_indexes(cur: sqlite3.Cursor) -> None:
    cur.executescript(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_team_members_recovery_phone
            ON team_members(recovery_phone) WHERE recovery_phone != '';
        CREATE TABLE IF NOT EXISTS workspaces (
            id TEXT PRIMARY KEY,
            slug TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            client_name TEXT NOT NULL DEFAULT '',
            brand_color TEXT NOT NULL DEFAULT '#8B1E20',
            mail_domain TEXT NOT NULL DEFAULT 'axitex.local',
            settings_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workspace_members (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
            role_id TEXT NOT NULL DEFAULT 'team_member',
            is_default INTEGER NOT NULL DEFAULT 0,
            joined_at TEXT NOT NULL,
            PRIMARY KEY (workspace_id, member_id)
        );

        CREATE TABLE IF NOT EXISTS user_invites (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            name TEXT NOT NULL,
            login_id TEXT NOT NULL,
            role_id TEXT NOT NULL DEFAULT 'team_member',
            token TEXT UNIQUE NOT NULL,
            invited_by TEXT REFERENCES team_members(id),
            expires_at TEXT NOT NULL,
            accepted_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS role_permissions (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            role_id TEXT NOT NULL,
            permission_key TEXT NOT NULL,
            allowed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (workspace_id, role_id, permission_key)
        );

        CREATE TABLE IF NOT EXISTS task_checklist_items (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            is_done INTEGER NOT NULL DEFAULT 0,
            assignee_id TEXT REFERENCES team_members(id),
            due_date TEXT,
            position INTEGER NOT NULL DEFAULT 0,
            effort_weight REAL NOT NULL DEFAULT 1.0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_comments (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            author_id TEXT NOT NULL REFERENCES team_members(id),
            body TEXT NOT NULL,
            mentions_json TEXT NOT NULL DEFAULT '[]',
            edited_at TEXT,
            deleted_at TEXT,
            source TEXT NOT NULL DEFAULT 'web',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS attachments (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
            comment_id TEXT REFERENCES task_comments(id) ON DELETE CASCADE,
            uploader_id TEXT NOT NULL REFERENCES team_members(id),
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            scan_status TEXT NOT NULL DEFAULT 'clean',
            scan_detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS eod_updates (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            author_id TEXT NOT NULL REFERENCES team_members(id),
            update_date TEXT NOT NULL,
            done_today TEXT NOT NULL,
            blockers TEXT NOT NULL DEFAULT '',
            plan_tomorrow TEXT NOT NULL,
            linked_task_ids_json TEXT NOT NULL DEFAULT '[]',
            timesheet_hours REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (workspace_id, project_id, author_id, update_date)
        );

        CREATE TABLE IF NOT EXISTS eod_job_runs (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            run_date TEXT NOT NULL,
            job_type TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (workspace_id, project_id, run_date, job_type)
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            link_type TEXT NOT NULL DEFAULT 'task',
            link_id TEXT,
            project_id TEXT,
            is_read INTEGER NOT NULL DEFAULT 0,
            actor_id TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notification_preferences (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            in_app INTEGER NOT NULL DEFAULT 1,
            email INTEGER NOT NULL DEFAULT 1,
            push INTEGER NOT NULL DEFAULT 1,
            unsubscribed_all INTEGER NOT NULL DEFAULT 0,
            opt_out_token TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (workspace_id, member_id, event_type)
        );

        CREATE TABLE IF NOT EXISTS notification_deliveries (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            notification_id TEXT,
            member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
            channel TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            next_retry_at TEXT,
            last_error TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}',
            sent_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS push_subscriptions (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
            endpoint TEXT NOT NULL,
            p256dh TEXT NOT NULL DEFAULT '',
            auth TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS email_outbox (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            to_email TEXT NOT NULL,
            subject TEXT NOT NULL,
            body_text TEXT NOT NULL,
            body_html TEXT NOT NULL DEFAULT '',
            reply_to TEXT NOT NULL DEFAULT '',
            headers_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'sent',
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS mail_inbound_log (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            from_email TEXT NOT NULL,
            to_email TEXT NOT NULL,
            subject TEXT NOT NULL,
            action_taken TEXT NOT NULL,
            target_id TEXT,
            status TEXT NOT NULL DEFAULT 'processed',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS custom_fields (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            field_key TEXT NOT NULL,
            field_type TEXT NOT NULL DEFAULT 'text',
            options_json TEXT NOT NULL DEFAULT '[]',
            required INTEGER NOT NULL DEFAULT 0,
            position INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS project_workflows (
            project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            statuses_json TEXT NOT NULL DEFAULT '[]',
            transitions_json TEXT NOT NULL DEFAULT '{}',
            required_fields_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS automation_rules (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            project_id TEXT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1,
            trigger_type TEXT NOT NULL,
            trigger_config_json TEXT NOT NULL DEFAULT '{}',
            action_type TEXT NOT NULL,
            action_config_json TEXT NOT NULL DEFAULT '{}',
            last_run_at TEXT,
            run_count INTEGER NOT NULL DEFAULT 0,
            created_by TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS automation_runs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            rule_id TEXT NOT NULL REFERENCES automation_rules(id) ON DELETE CASCADE,
            task_id TEXT,
            status TEXT NOT NULL DEFAULT 'success',
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS integration_configs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            provider TEXT NOT NULL,
            name TEXT NOT NULL,
            config_json TEXT NOT NULL DEFAULT '{}',
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_git_links (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            provider TEXT NOT NULL,
            link_type TEXT NOT NULL DEFAULT 'pr',
            repo TEXT NOT NULL,
            ref_id TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            author TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_external_links (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            provider TEXT NOT NULL,
            link_type TEXT NOT NULL DEFAULT 'drive',
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            event_start TEXT,
            event_end TEXT,
            created_by TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS api_tokens (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            token_prefix TEXT NOT NULL,
            token_hash TEXT UNIQUE NOT NULL,
            scopes_json TEXT NOT NULL DEFAULT '["read"]',
            created_by TEXT,
            last_used_at TEXT,
            expires_at TEXT,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS webhooks (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            secret TEXT NOT NULL,
            events_json TEXT NOT NULL DEFAULT '["*"]',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_by TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS webhook_deliveries (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            webhook_id TEXT NOT NULL REFERENCES webhooks(id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            response_status INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'sent',
            attempts INTEGER NOT NULL DEFAULT 1,
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS timesheet_period_locks (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            locked_by TEXT REFERENCES team_members(id),
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS regional_calendars (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            region_code TEXT NOT NULL,
            name TEXT NOT NULL,
            work_days TEXT NOT NULL DEFAULT '1,2,3,4,5',
            timezone TEXT NOT NULL DEFAULT 'UTC',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS holidays (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            region_code TEXT NOT NULL DEFAULT 'GLOBAL',
            holiday_date TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS member_leaves (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            leave_type TEXT NOT NULL DEFAULT 'PTO',
            hours_per_day REAL NOT NULL DEFAULT 8.0,
            status TEXT NOT NULL DEFAULT 'approved',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS retention_policies (
            workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
            audit_days INTEGER NOT NULL DEFAULT 365,
            archive_days INTEGER NOT NULL DEFAULT 180,
            attachment_days INTEGER NOT NULL DEFAULT 365,
            notification_days INTEGER NOT NULL DEFAULT 90,
            updated_by TEXT,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL DEFAULT '',
            actor_id TEXT,
            actor_login TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL DEFAULT '',
            before_json TEXT NOT NULL DEFAULT '',
            after_json TEXT NOT NULL DEFAULT '',
            ip_address TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'success',
            detail TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
        BEFORE UPDATE ON audit_log
        BEGIN
            SELECT RAISE(ABORT, 'audit_log is immutable and cannot be updated');
        END;

        CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
        BEFORE DELETE ON audit_log
        BEGIN
            SELECT RAISE(ABORT, 'audit_log is immutable and cannot be deleted');
        END;

        -- Performance indexes (#24)
        CREATE INDEX IF NOT EXISTS idx_projects_ws_arch ON projects(workspace_id, archived_at);
        CREATE INDEX IF NOT EXISTS idx_tasks_ws_proj ON tasks(workspace_id, project_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_ws_status ON tasks(workspace_id, status, position);
        CREATE INDEX IF NOT EXISTS idx_tasks_assignee ON tasks(assignee_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_task_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(workspace_id, due_date);
        CREATE INDEX IF NOT EXISTS idx_ts_ws_proj ON timesheets(workspace_id, project_id);
        CREATE INDEX IF NOT EXISTS idx_ts_member_date ON timesheets(workspace_id, member_id, work_date);
        CREATE INDEX IF NOT EXISTS idx_ts_task ON timesheets(task_id);
        CREATE INDEX IF NOT EXISTS idx_ts_status ON timesheets(workspace_id, status);
        CREATE INDEX IF NOT EXISTS idx_disc_ws_proj ON discussions(workspace_id, project_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_alloc_ws_mem ON capacity_allocations(workspace_id, member_id, start_date, end_date);
        CREATE INDEX IF NOT EXISTS idx_alloc_proj ON capacity_allocations(project_id);
        CREATE INDEX IF NOT EXISTS idx_chk_task ON task_checklist_items(task_id, position);
        CREATE INDEX IF NOT EXISTS idx_cmt_task ON task_comments(task_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_att_task ON attachments(task_id);
        CREATE INDEX IF NOT EXISTS idx_eod_project_day ON eod_updates(workspace_id, project_id, update_date, created_at);
        CREATE INDEX IF NOT EXISTS idx_notif_member ON notifications(workspace_id, member_id, is_read, created_at);
        CREATE INDEX IF NOT EXISTS idx_audit_ws_time ON audit_log(workspace_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_audit_event ON audit_log(event_type, created_at);
        """
    )


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);"
    )
    row = cur.execute(
        "SELECT value FROM app_meta WHERE key = 'schema_version'"
    ).fetchone()
    existing_version = row["value"] if row else None

    if existing_version not in ("3.0-pure-python-rbac", "4.0-enterprise-workspaces", "5.0-hardened-enterprise", SCHEMA_VERSION):
        cur.executescript(
            """
            PRAGMA foreign_keys = OFF;
            DROP TABLE IF EXISTS audit_log;
            DROP TABLE IF EXISTS retention_policies;
            DROP TABLE IF EXISTS member_leaves;
            DROP TABLE IF EXISTS holidays;
            DROP TABLE IF EXISTS regional_calendars;
            DROP TABLE IF EXISTS timesheet_period_locks;
            DROP TABLE IF EXISTS user_invites;
            DROP TABLE IF EXISTS webhook_deliveries;
            DROP TABLE IF EXISTS webhooks;
            DROP TABLE IF EXISTS api_tokens;
            DROP TABLE IF EXISTS task_external_links;
            DROP TABLE IF EXISTS task_git_links;
            DROP TABLE IF EXISTS integration_configs;
            DROP TABLE IF EXISTS automation_runs;
            DROP TABLE IF EXISTS automation_rules;
            DROP TABLE IF EXISTS project_workflows;
            DROP TABLE IF EXISTS custom_fields;
            DROP TABLE IF EXISTS mail_inbound_log;
            DROP TABLE IF EXISTS email_outbox;
            DROP TABLE IF EXISTS push_subscriptions;
            DROP TABLE IF EXISTS notification_deliveries;
            DROP TABLE IF EXISTS notification_preferences;
            DROP TABLE IF EXISTS notifications;
            DROP TABLE IF EXISTS attachments;
            DROP TABLE IF EXISTS task_comments;
            DROP TABLE IF EXISTS task_checklist_items;
            DROP TABLE IF EXISTS role_permissions;
            DROP TABLE IF EXISTS workspace_members;
            DROP TABLE IF EXISTS workspaces;
            DROP TABLE IF EXISTS capacity_allocations;
            DROP TABLE IF EXISTS sessions;
            DROP TABLE IF EXISTS project_members;
            DROP TABLE IF EXISTS activity_log;
            DROP TABLE IF EXISTS discussions;
            DROP TABLE IF EXISTS timesheets;
            DROP TABLE IF EXISTS tasks;
            DROP TABLE IF EXISTS projects;
            DROP TABLE IF EXISTS team_members;
            PRAGMA foreign_keys = ON;
            """
        )
        cur.executescript(
            """
            CREATE TABLE team_members (
                id TEXT PRIMARY KEY,
                login_id TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL DEFAULT '',
                role_type TEXT NOT NULL DEFAULT 'employee',
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                department TEXT NOT NULL,
                location TEXT NOT NULL,
                timezone TEXT NOT NULL,
                utc_offset REAL NOT NULL,
                capacity_hours REAL NOT NULL DEFAULT 40,
                avatar_bg TEXT NOT NULL,
                initials TEXT NOT NULL,
                email TEXT NOT NULL,
                availability TEXT NOT NULL DEFAULT 'Available',
                is_active INTEGER NOT NULL DEFAULT 1,
                region_code TEXT NOT NULL DEFAULT 'IN',
                recovery_phone TEXT NOT NULL DEFAULT '',
                pending_recovery_phone TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE sessions (
                token TEXT PRIMARY KEY,
                member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
                active_workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE projects (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                code TEXT NOT NULL,
                name TEXT NOT NULL,
                client TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'On Track',
                color TEXT NOT NULL DEFAULT '#8B1E20',
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                budget_hours REAL NOT NULL DEFAULT 240,
                financial_budget REAL,
                currency_code TEXT NOT NULL DEFAULT 'USD',
                description TEXT NOT NULL DEFAULT '',
                lead_id TEXT REFERENCES team_members(id),
                approver_id TEXT REFERENCES team_members(id),
                archived_at TEXT,
                archived_by TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE project_members (
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
                project_role TEXT,
                PRIMARY KEY (project_id, member_id)
            );

            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                parent_task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'planned',
                priority TEXT NOT NULL DEFAULT 'medium',
                assignee_id TEXT REFERENCES team_members(id),
                reviewer_id TEXT REFERENCES team_members(id),
                start_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                estimated_hours REAL NOT NULL DEFAULT 8,
                logged_hours REAL NOT NULL DEFAULT 0,
                is_milestone INTEGER NOT NULL DEFAULT 0,
                depends_on TEXT,
                position INTEGER NOT NULL DEFAULT 0,
                tags TEXT NOT NULL DEFAULT '',
                custom_values_json TEXT NOT NULL DEFAULT '{}',
                recurrence_rule TEXT,
                archived_at TEXT,
                archived_by TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE timesheets (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
                member_id TEXT NOT NULL REFERENCES team_members(id),
                work_date TEXT NOT NULL,
                hours REAL NOT NULL,
                billable INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'submitted',
                reviewer_note TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                idempotency_key TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE discussions (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                author_id TEXT NOT NULL REFERENCES team_members(id),
                message TEXT NOT NULL,
                linked_task_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE activity_log (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                actor_id TEXT,
                action TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_title TEXT NOT NULL,
                project_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE capacity_allocations (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL DEFAULT 'ws-axitex',
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                member_id TEXT NOT NULL REFERENCES team_members(id) ON DELETE CASCADE,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                daily_hours REAL NOT NULL,
                work_days TEXT NOT NULL DEFAULT '1,2,3,4,5',
                role_label TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        _create_extension_tables_and_indexes(cur)
        if is_demo_seed_enabled():
            seed_data(conn)
            seed_capacity_allocations(conn)
            seed_enterprise_features(conn)
        cur.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', ?)",
            (SCHEMA_VERSION,),
        )
    elif existing_version != SCHEMA_VERSION:
        _ensure_column(cur, "team_members", "is_active", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(cur, "team_members", "region_code", "TEXT NOT NULL DEFAULT 'IN'")
        _ensure_column(cur, "team_members", "recovery_phone", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "team_members", "pending_recovery_phone", "TEXT NOT NULL DEFAULT ''")
        cur.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_team_members_recovery_phone ON team_members(recovery_phone) WHERE recovery_phone != ''"
        )
        _ensure_column(cur, "sessions", "active_workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _ensure_column(cur, "projects", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _ensure_column(cur, "projects", "financial_budget", "REAL")
        _ensure_column(cur, "projects", "currency_code", "TEXT NOT NULL DEFAULT 'USD'")
        _ensure_column(cur, "projects", "approver_id", "TEXT REFERENCES team_members(id)")
        _ensure_column(cur, "projects", "archived_at", "TEXT")
        _ensure_column(cur, "projects", "archived_by", "TEXT")
        _ensure_column(cur, "project_members", "project_role", "TEXT")
        _ensure_column(cur, "tasks", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _ensure_column(cur, "tasks", "parent_task_id", "TEXT REFERENCES tasks(id) ON DELETE CASCADE")
        _ensure_column(cur, "tasks", "reviewer_id", "TEXT REFERENCES team_members(id)")
        _ensure_column(cur, "tasks", "custom_values_json", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(cur, "tasks", "recurrence_rule", "TEXT")
        _ensure_column(cur, "tasks", "archived_at", "TEXT")
        _ensure_column(cur, "tasks", "archived_by", "TEXT")
        _ensure_column(cur, "timesheets", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _ensure_column(cur, "timesheets", "reviewer_note", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "timesheets", "idempotency_key", "TEXT")
        _ensure_column(cur, "discussions", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _ensure_column(cur, "activity_log", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _ensure_column(cur, "capacity_allocations", "workspace_id", "TEXT NOT NULL DEFAULT 'ws-axitex'")
        _create_extension_tables_and_indexes(cur)
        if is_demo_seed_enabled() and cur.execute("SELECT COUNT(*) FROM team_members").fetchone()[0] > 0:
            seed_enterprise_features(conn)
        cur.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', ?)",
            (SCHEMA_VERSION,),
        )
    else:
        _create_extension_tables_and_indexes(cur)

    conn.commit()
    conn.close()


def _d(offset_days: int) -> str:
    return (date.today() + timedelta(days=offset_days)).isoformat()


def seed_capacity_allocations(conn: sqlite3.Connection) -> None:
    now_iso = _utc_now_iso()
    cur = conn.cursor()
    existing_projects = {r["id"] for r in cur.execute("SELECT id FROM projects").fetchall()}
    existing_members = {r["id"] for r in cur.execute("SELECT id FROM team_members").fetchall()}

    allocations = [
        ("ca-01", "ws-axitex", "p-erp", "m-abhrajyoti", _d(-7), _d(24), 4.0, "1,2,3,4,5", "Architecture & RBAC Lead", "Core Python engine architecture and security governance", now_iso, now_iso),
        ("ca-02", "ws-axitex", "p-power", "m-abhrajyoti", _d(-6), _d(18), 2.0, "1,2,3,4,5", "Solution Oversight", "Enterprise Dataverse connector and executive sign-off", now_iso, now_iso),
        ("ca-03", "ws-axitex", "p-portal", "m-abhrajyoti", _d(-6), _d(15), 1.5, "1,2,3,4,5", "Release Review", "Client portal architecture review and UAT approval", now_iso, now_iso),
        ("ca-04", "ws-axitex", "p-power", "m-saurav", _d(-7), _d(22), 5.5, "1,2,3,4,5", "Power Platform Lead", "Power Automate invoice flows, Dataverse, and Power BI", now_iso, now_iso),
        ("ca-05", "ws-axitex", "p-erp", "m-saurav", _d(-6), _d(18), 2.5, "1,2,3,4,5", "API Integration", "DirectQuery metrics connector into Python SQLite", now_iso, now_iso),
        ("ca-06", "ws-axitex", "p-power", "m-vidushi", _d(-7), _d(18), 4.0, "1,2,3,4,5", "UAT Lead Analyst", "Finance stakeholder UAT test scripts & gap register", now_iso, now_iso),
        ("ca-07", "ws-axitex", "p-portal", "m-vidushi", _d(-6), _d(15), 3.5, "1,2,3,4,5", "Business Analysis", "Onboarding BRD traceability and beta sign-off criteria", now_iso, now_iso),
        ("ca-08", "ws-axitex", "p-growth", "m-subham", _d(-7), _d(26), 4.5, "1,2,3,4,5", "Growth & Funnel Lead", "Outreach cadence and attribution analytics", now_iso, now_iso),
        ("ca-09", "ws-axitex", "p-erp", "m-subham", _d(-4), _d(22), 2.0, "1,2,3,4,5", "Sales Digest Specs", "Weekly executive reporting KPI specifications", now_iso, now_iso),
        ("ca-10", "ws-axitex", "p-portal", "m-anik", _d(-7), _d(18), 5.5, "1,2,3,4,5", "UI/UX Lead", "Design tokens and interactive client onboarding wizard", now_iso, now_iso),
        ("ca-11", "ws-axitex", "p-growth", "m-anik", _d(-6), _d(16), 3.5, "1,2,3,4,5", "Campaign Landing UI", "High-conversion ROI demo landing page build", now_iso, now_iso),
    ]
    valid = [a for a in allocations if a[2] in existing_projects and a[3] in existing_members]
    if valid:
        cur.executemany(
            """
            INSERT OR IGNORE INTO capacity_allocations
            (id, workspace_id, project_id, member_id, start_date, end_date, daily_hours, work_days, role_label, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            valid,
        )


def seed_data(conn: sqlite3.Connection) -> None:
    """Seed demo accounts, projects, tasks, and timesheets ONLY when AXITEX_SEED_DEMO=1."""
    now_iso = _utc_now_iso()
    cur = conn.cursor()

    members = [
        ("m-abhrajyoti", "abhrajyoti.sarkar", "", "admin", "Abhrajyoti Sarkar", "Technology Lead", "Architecture & Delivery", "Kolkata, IN", "Asia/Kolkata", 5.5, 40, "#8B1E20", "AS", "abhrajyoti.sarkar@axitex.io", "Available", 1, "IN"),
        ("m-saurav", "saurav.soti", "", "employee", "Saurav Kumar Soti", "Power Platform Lead Developer", "Power Platform Engineering", "Bengaluru, IN", "Asia/Kolkata", 5.5, 40, "#E66A1F", "SS", "saurav.soti@axitex.io", "In Deep Focus", 1, "IN"),
        ("m-vidushi", "vidushi.sharma", "", "employee", "Vidushi Sharma", "Business Analyst", "Business Analysis", "Delhi NCR, IN", "Asia/Kolkata", 5.5, 40, "#6D1517", "VS", "vidushi.sharma@axitex.io", "Available", 1, "IN"),
        ("m-subham", "subham.kumar", "", "employee", "Subham Kumar", "Sales Head & Social Media Analyst", "Growth & Sales", "Mumbai, IN", "Asia/Kolkata", 5.5, 40, "#C85612", "SK", "subham.kumar@axitex.io", "In Meeting", 1, "IN"),
        ("m-anik", "anik.mandal", "", "employee", "Anik Mandal", "UI & UX Lead Developer", "Design & Frontend", "Kolkata, IN", "Asia/Kolkata", 5.5, 40, "#3C3C3C", "AM", "anik.mandal@axitex.io", "Available", 1, "IN"),
    ]
    cur.executemany(
        """
        INSERT INTO team_members (id, login_id, password_hash, role_type, name, role, department, location, timezone, utc_offset, capacity_hours, avatar_bg, initials, email, availability, is_active, region_code)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        members,
    )

    projects = [
        ("p-power", "ws-axitex", "AX-201", "Power Platform Automation Suite", "Meridian Enterprise", "On Track", "#8B1E20", _d(-14), _d(22), 280, 42000.0, "USD", "Enterprise Dataverse workflows, Power Automate approvals, and Power BI operational analytics.", "m-saurav", "m-vidushi", None, None, now_iso),
        ("p-portal", "ws-axitex", "AX-202", "Axitex Client Experience Portal", "Crestline Financial", "At Risk", "#E66A1F", _d(-12), _d(18), 240, 36000.0, "USD", "Responsive customer onboarding portal with interactive design system and requirement traceability.", "m-abhrajyoti", "m-vidushi", None, None, now_iso),
        ("p-growth", "ws-axitex", "AX-203", "Digital Growth & CRM Funnel", "Axitex Growth Ops", "On Track", "#3C3C3C", _d(-10), _d(26), 190, 28500.0, "USD", "Omnichannel lead attribution dashboard, social campaign analytics, and high-converting landing flows.", "m-subham", "m-abhrajyoti", None, None, now_iso),
        ("p-erp", "ws-axitex", "AX-204", "Python Cloud Project Engine", "Axitex Core", "On Track", "#6D1517", _d(-8), _d(24), 210, 31500.0, "USD", "Pure Python web orchestration, role-based access controls, and automated client reporting.", "m-abhrajyoti", "m-abhrajyoti", None, None, now_iso),
    ]
    cur.executemany(
        """
        INSERT INTO projects (id, workspace_id, code, name, client, status, color, start_date, end_date, budget_hours, financial_budget, currency_code, description, lead_id, approver_id, archived_at, archived_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        projects,
    )

    project_members = [
        ("p-power", "m-abhrajyoti", "admin"),
        ("p-power", "m-saurav", "project_manager"),
        ("p-power", "m-vidushi", "approver"),
        ("p-portal", "m-abhrajyoti", "admin"),
        ("p-portal", "m-anik", "team_member"),
        ("p-portal", "m-vidushi", "team_member"),
        ("p-growth", "m-abhrajyoti", "admin"),
        ("p-growth", "m-subham", "project_manager"),
        ("p-growth", "m-anik", "team_member"),
        ("p-erp", "m-abhrajyoti", "admin"),
        ("p-erp", "m-saurav", "team_member"),
        ("p-erp", "m-subham", "read_only"),
    ]
    cur.executemany(
        "INSERT INTO project_members (project_id, member_id, project_role) VALUES (?, ?, ?)",
        project_members,
    )

    tasks = [
        ("t-201", "ws-axitex", "p-power", None, "Dataverse entity schema sign-off", "Finalize table relationships and security roles for Meridian ERP connectors.", "completed", "high", "m-saurav", "m-abhrajyoti", _d(-14), _d(-6), 100, 18, 7.5, 0, None, 0, "Power Platform · Data", "{}", None, None, None, now_iso),
        ("t-202", "ws-axitex", "p-portal", None, "Stakeholder BRD & user journey map", "Document client onboarding KPIs, compliance sign-offs, and acceptance criteria.", "completed", "high", "m-vidushi", "m-abhrajyoti", _d(-12), _d(-5), 100, 20, 6.5, 0, None, 1, "Analysis · BRD", "{}", None, None, None, now_iso),
        ("t-203", "ws-axitex", "p-growth", None, "Q4 campaign attribution taxonomy", "Standardize UTM tagging and funnel conversion stages across LinkedIn and X.", "completed", "medium", "m-subham", "m-abhrajyoti", _d(-10), _d(-4), 100, 14, 7.0, 0, None, 2, "Sales · Analytics", "{}", None, None, None, now_iso),
        ("t-204", "ws-axitex", "p-portal", None, "Axitex UI design system & tokens", "Deliver responsive maroon/orange component library and accessible contrast audit.", "in_review", "high", "m-anik", "m-abhrajyoti", _d(-8), _d(2), 90, 24, 8.0, 0, "t-202", 0, "UI/UX · Frontend", "{}", None, None, None, now_iso),
        ("t-205", "ws-axitex", "p-power", None, "Automated invoice approval flow", "Multi-stage Power Automate flow with escalation triggers and Teams notifications.", "in_review", "high", "m-saurav", "m-vidushi", _d(-7), _d(3), 85, 22, 7.5, 0, "t-201", 1, "Power Automate", "{}", None, None, None, now_iso),
        ("t-206", "ws-axitex", "p-portal", None, "Interactive client onboarding flow", "Build multi-step document upload and status verification views for Crestline.", "in_progress", "critical", "m-anik", None, _d(-5), _d(6), 60, 28, 7.5, 0, "t-204", 0, "Critical · UI/UX", "{}", None, None, None, now_iso),
        ("t-207", "ws-axitex", "p-power", None, "UAT test scripts & gap register", "Validate edge-case approval scenarios with Meridian finance stakeholders.", "in_progress", "high", "m-vidushi", None, _d(-4), _d(7), 55, 18, 5.5, 0, "t-205", 1, "Business Analysis", "{}", None, None, None, now_iso),
        ("t-208", "ws-axitex", "p-growth", None, "Enterprise outreach & social calendar", "Launch enterprise demo funnel and publish 12 product case-study posts.", "in_progress", "high", "m-subham", None, _d(-4), _d(9), 50, 20, 0.0, 0, "t-203", 2, "Growth · Social", "{}", None, None, None, now_iso),
        ("t-209", "ws-axitex", "p-erp", None, "RBAC security & architecture review", "Audit role permissions, scrypt hashing, and pure Python API response latency.", "in_progress", "critical", "m-abhrajyoti", None, _d(-3), _d(5), 70, 0, 11.5, 1, None, 3, "Milestone · Lead", "{}", None, None, None, now_iso),
        ("t-210", "ws-axitex", "p-power", None, "Power BI executive KPI connector", "Connect live Python SQLite metrics into Power BI DirectQuery executive deck.", "planned", "high", "m-saurav", None, _d(5), _d(14), 10, 24, 0.0, 0, "t-205", 0, "Power BI · API", "{}", None, None, None, now_iso),
        ("t-211", "ws-axitex", "p-portal", None, "Portal beta sign-off milestone", "Client UAT milestone with Vidushi and Anik before Crestline production release.", "planned", "critical", "m-vidushi", None, _d(8), _d(15), 0, 0, 0.0, 1, "t-206", 1, "Milestone · UAT", "{}", None, None, None, now_iso),
        ("t-212", "ws-axitex", "p-growth", None, "High-conversion demo landing page", "Design and ship interactive ROI showcase aligned with Subham's campaign hooks.", "planned", "medium", "m-anik", None, _d(7), _d(16), 0, 18, 0.0, 0, "t-208", 2, "UI/UX · Growth", "{}", None, None, None, now_iso),
        ("t-213", "ws-axitex", "p-erp", None, "Automated weekly sales digest API", "Export pipeline and project utilization snapshots for executive review.", "backlog", "medium", "m-subham", None, _d(14), _d(22), 0, 14, 0.0, 0, "t-209", 0, "Reporting · Sales", "{}", None, None, None, now_iso),
        ("t-214", "ws-axitex", "p-erp", None, "Production failover & backup drill", "Schedule automated SQLite backup verification and load benchmarks.", "backlog", "medium", "m-abhrajyoti", None, _d(16), _d(24), 0, 16, 0.0, 0, "t-209", 1, "Architecture", "{}", None, None, None, now_iso),
    ]
    cur.executemany(
        """
        INSERT INTO tasks (id, workspace_id, project_id, parent_task_id, title, description, status, priority, assignee_id, reviewer_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, custom_values_json, recurrence_rule, archived_at, archived_by, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        tasks,
    )

    timesheets = [
        ("ts-01", "ws-axitex", "t-201", "p-power", "m-saurav", _d(-6), 7.5, 1, "approved", "", "Dataverse schema validation and security role setup", None, now_iso),
        ("ts-02", "ws-axitex", "t-202", "p-portal", "m-vidushi", _d(-6), 6.5, 1, "approved", "", "Client BRD workshops and user journey mapping", None, now_iso),
        ("ts-03", "ws-axitex", "t-204", "p-portal", "m-anik", _d(-5), 8.0, 1, "approved", "", "Axitex UI design tokens and responsive grid audit", None, now_iso),
        ("ts-04", "ws-axitex", "t-203", "p-growth", "m-subham", _d(-5), 7.0, 1, "approved", "", "CRM funnel taxonomy and social tracking links", None, now_iso),
        ("ts-05", "ws-axitex", "t-205", "p-power", "m-saurav", _d(-4), 7.5, 1, "submitted", "", "Power Automate invoice routing and fallback testing", None, now_iso),
        ("ts-06", "ws-axitex", "t-209", "p-erp", "m-abhrajyoti", _d(-3), 6.5, 0, "approved", "", "Pure Python backend architecture and RBAC design review", None, now_iso),
        ("ts-07", "ws-axitex", "t-206", "p-portal", "m-anik", _d(-3), 7.5, 1, "submitted", "", "Interactive onboarding wizard prototype & validation", None, now_iso),
        ("ts-08", "ws-axitex", "t-207", "p-power", "m-vidushi", _d(-2), 5.5, 1, "submitted", "", "Drafted UAT sign-off scenarios with Meridian finance", None, now_iso),
        ("ts-09", "ws-axitex", "t-208", "p-growth", "m-subham", _d(-1), 6.0, 1, "draft", "", "Campaign copy & lead scoring review", None, now_iso),
        ("ts-10", "ws-axitex", "t-209", "p-erp", "m-abhrajyoti", _d(0), 5.0, 0, "approved", "", "Security audit on session tokens and SQLite queries", None, now_iso),
        ("ts-11", "ws-axitex", "t-206", "p-portal", "m-anik", _d(0), 4.0, 1, "draft", "", "Accessibility contrast & mobile spacing refinements", None, now_iso),
        ("ts-12", "ws-axitex", "t-207", "p-power", "m-vidushi", _d(0), 4.5, 1, "draft", "", "Traceability matrix alignment with Saurav", None, now_iso),
    ]
    cur.executemany(
        """
        INSERT INTO timesheets (id, workspace_id, task_id, project_id, member_id, work_date, hours, billable, status, reviewer_note, notes, idempotency_key, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        timesheets,
    )

    discussions = [
        ("d-01", "ws-axitex", "p-power", "m-saurav", "Invoice approval flow passed end-to-end staging tests. Ready for Vidushi's UAT sign-off checklist.", "t-205", now_iso),
        ("d-02", "ws-axitex", "p-power", "m-vidushi", "Reviewed the exception path with Meridian finance — adding two currency threshold checks to the UAT register today.", "t-207", now_iso),
        ("d-03", "ws-axitex", "p-portal", "m-anik", "Uploaded the updated Axitex design tokens and onboarding step states. Ready for Lead architecture review.", "t-204", now_iso),
        ("d-04", "ws-axitex", "p-growth", "m-subham", "Attribution funnel is live in CRM. Aligning with Anik on the landing page CTA hierarchy.", "t-208", now_iso),
        ("d-05", "ws-axitex", "p-erp", "m-abhrajyoti", "Role-based access controls, immutable audit trail, and rolling calendars are active across every route.", "t-209", now_iso),
    ]
    cur.executemany(
        """
        INSERT INTO discussions (id, workspace_id, project_id, author_id, message, linked_task_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        discussions,
    )

    activities = [
        ("a-01", "ws-axitex", "m-abhrajyoti", "completed security review on", "task", "RBAC security & architecture review", "p-erp", now_iso),
        ("a-02", "ws-axitex", "m-anik", "moved to In Review", "task", "Axitex UI design system & tokens", "p-portal", now_iso),
        ("a-03", "ws-axitex", "m-vidushi", "logged 5.5h on", "timesheet", "UAT test scripts & gap register", "p-power", now_iso),
        ("a-04", "ws-axitex", "m-saurav", "moved to In Review", "task", "Automated invoice approval flow", "p-power", now_iso),
        ("a-05", "ws-axitex", "m-subham", "posted update in", "discussion", "Digital Growth & CRM Funnel", "p-growth", now_iso),
    ]
    cur.executemany(
        """
        INSERT INTO activity_log (id, workspace_id, actor_id, action, target_type, target_title, project_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        activities,
    )


def seed_enterprise_features(conn: sqlite3.Connection) -> None:
    now_iso = _utc_now_iso()
    cur = conn.cursor()

    cur.executemany(
        """
        INSERT OR IGNORE INTO workspaces (id, slug, name, client_name, brand_color, mail_domain, settings_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("ws-axitex", "axitex-core", "Axitex Core Delivery", "Axitex Software", "#8B1E20", "axitex.local", '{"allow_email_intake": true, "due_soon_days": 2, "daily_timesheet_cap_hours": 12.0}', now_iso),
            ("ws-crestline", "crestline-client", "Crestline Client Hub", "Crestline Financial", "#E66A1F", "crestline.axitex.local", '{"allow_email_intake": true, "due_soon_days": 2, "daily_timesheet_cap_hours": 12.0}', now_iso),
        ],
    )

    ws1_members = [
        ("ws-axitex", "m-abhrajyoti", "admin", 1, now_iso),
        ("ws-axitex", "m-saurav", "project_manager", 1, now_iso),
        ("ws-axitex", "m-vidushi", "approver", 1, now_iso),
        ("ws-axitex", "m-subham", "team_member", 1, now_iso),
        ("ws-axitex", "m-anik", "team_member", 1, now_iso),
    ]
    ws2_members = [
        ("ws-crestline", "m-abhrajyoti", "admin", 0, now_iso),
        ("ws-crestline", "m-anik", "project_manager", 0, now_iso),
        ("ws-crestline", "m-vidushi", "approver", 0, now_iso),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO workspace_members (workspace_id, member_id, role_id, is_default, joined_at) VALUES (?, ?, ?, ?, ?)",
        ws1_members + ws2_members,
    )

    seed_role_permissions(conn, "ws-axitex")
    seed_role_permissions(conn, "ws-crestline")

    # Regional calendars
    cur.executemany(
        """
        INSERT OR IGNORE INTO regional_calendars (id, workspace_id, region_code, name, work_days, timezone, created_at)
        VALUES (?, 'ws-axitex', ?, ?, ?, ?, ?)
        """,
        [
            ("cal-in", "IN", "India Standard (Mon–Fri)", "1,2,3,4,5", "Asia/Kolkata", now_iso),
            ("cal-us", "US", "United States (Mon–Fri)", "1,2,3,4,5", "America/New_York", now_iso),
            ("cal-eu", "EU", "Europe Central (Mon–Fri)", "1,2,3,4,5", "Europe/Berlin", now_iso),
        ],
    )

    # Isolated project in ws-crestline
    cur.execute(
        """
        INSERT OR IGNORE INTO projects (id, workspace_id, code, name, client, status, color, start_date, end_date, budget_hours, financial_budget, currency_code, description, lead_id, approver_id, archived_at, archived_by, created_at)
        VALUES (?, 'ws-crestline', 'CL-101', 'Crestline Wealth Client Space', 'Crestline Financial', 'On Track', '#E66A1F', ?, ?, 160, 24000.0, 'USD', 'Dedicated client-isolated wealth onboarding portal workspace.', 'm-anik', 'm-vidushi', NULL, NULL, ?)
        """,
        ("p-cl-portal", _d(-10), _d(28), now_iso),
    )
    cur.executemany(
        "INSERT OR IGNORE INTO project_members (project_id, member_id, project_role) VALUES (?, ?, ?)",
        [
            ("p-cl-portal", "m-abhrajyoti", "admin"),
            ("p-cl-portal", "m-anik", "project_manager"),
            ("p-cl-portal", "m-vidushi", "approver"),
        ],
    )
    cur.executemany(
        """
        INSERT OR IGNORE INTO tasks (id, workspace_id, project_id, parent_task_id, title, description, status, priority, assignee_id, reviewer_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, custom_values_json, recurrence_rule, archived_at, archived_by, updated_at)
        VALUES (?, 'ws-crestline', 'p-cl-portal', NULL, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, 0, NULL, ?, ?, '{}', NULL, NULL, NULL, ?)
        """,
        [
            ("t-cl-01", "Crestline SSO & KYC compliance audit", "Verify OAuth2 claims and client tenant isolation.", "in_progress", "critical", "m-anik", _d(-5), _d(8), 50, 20, 9.0, 0, "Security · KYC", now_iso),
            ("t-cl-02", "Crestline portfolio PDF export", "Generate quarterly client statements.", "planned", "high", "m-vidushi", _d(2), _d(15), 0, 14, 0.0, 1, "Reporting", now_iso),
        ],
    )

    if cur.execute("SELECT COUNT(*) FROM task_checklist_items").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT OR IGNORE INTO task_checklist_items (id, workspace_id, task_id, title, is_done, assignee_id, due_date, position, effort_weight, created_at, updated_at)
            VALUES (?, 'ws-axitex', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("chk-01", "t-206", "Design multi-step document upload UI", 1, "m-anik", _d(2), 0, 2.0, now_iso, now_iso),
                ("chk-02", "t-206", "Wire KYC validation error states", 1, "m-anik", _d(4), 1, 1.0, now_iso, now_iso),
                ("chk-03", "t-206", "Complete responsive mobile QA pass", 0, "m-vidushi", _d(6), 2, 2.0, now_iso, now_iso),
                ("chk-04", "t-207", "Draft EUR/USD currency threshold test cases", 1, "m-vidushi", _d(3), 0, 1.0, now_iso, now_iso),
                ("chk-05", "t-207", "Review edge-case rejections with Meridian", 0, "m-saurav", _d(7), 1, 1.0, now_iso, now_iso),
            ],
        )

    cur.execute(
        """
        INSERT OR IGNORE INTO tasks (id, workspace_id, project_id, parent_task_id, title, description, status, priority, assignee_id, reviewer_id, start_date, due_date, progress, estimated_hours, logged_hours, is_milestone, depends_on, position, tags, custom_values_json, recurrence_rule, archived_at, archived_by, updated_at)
        VALUES ('t-206a', 'ws-axitex', 'p-portal', 't-206', 'Onboarding step-indicator accessibility audit', 'Verify keyboard focus ring and ARIA labels across steps 1-4.', 'completed', 'high', 'm-anik', 'm-abhrajyoti', ?, ?, 100, 8, 0.0, 0, NULL, 0, 'Accessibility · Subtask', '{}', NULL, NULL, NULL, ?)
        """,
        (_d(-4), _d(1), now_iso),
    )

    if cur.execute("SELECT COUNT(*) FROM task_comments").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT OR IGNORE INTO task_comments (id, workspace_id, project_id, task_id, author_id, body, mentions_json, edited_at, deleted_at, source, created_at)
            VALUES (?, 'ws-axitex', ?, ?, ?, ?, ?, NULL, NULL, 'web', ?)
            """,
            [
                ("cmt-01", "p-portal", "t-206", "m-anik", "Completed the upload step layout — @vidushi.sharma please verify the KYC field labels.", '["m-vidushi"]', now_iso),
                ("cmt-02", "p-power", "t-205", "m-saurav", "Staging webhook retry checks look green. Ready for @abhrajyoti.sarkar final review.", '["m-abhrajyoti"]', now_iso),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM custom_fields").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT OR IGNORE INTO custom_fields (id, workspace_id, project_id, name, field_key, field_type, options_json, required, position, created_at)
            VALUES (?, 'ws-axitex', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("cf-01", "p-portal", "Release Environment", "release_env", "dropdown", '["Staging", "UAT", "Production"]', 0, 0, now_iso),
                ("cf-02", "p-portal", "Story Points", "story_points", "number", "[]", 0, 1, now_iso),
                ("cf-03", "p-power", "Target Sign-off Date", "target_signoff_date", "date", "[]", 0, 0, now_iso),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM automation_rules").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT OR IGNORE INTO automation_rules (id, workspace_id, project_id, name, description, enabled, trigger_type, trigger_config_json, action_type, action_config_json, last_run_at, run_count, created_by, created_at)
            VALUES (?, 'ws-axitex', NULL, ?, ?, 1, ?, ?, ?, ?, NULL, 0, 'm-abhrajyoti', ?)
            """,
            [
                ("auto-01", "Move task to In Review when checklist completes", "Automatically advances any task to In Review once all checklist items are ticked.", "checklist_completed", "{}", "move_status", '{"target_status": "in_review"}', now_iso),
                ("auto-02", "Assign Technology Lead as reviewer on In Review", "Assigns Abhrajyoti Sarkar as reviewer whenever a task enters In Review.", "status_changed", '{"to_status": "in_review"}', "assign_reviewer", '{"member_id": "m-abhrajyoti"}', now_iso),
                ("auto-03", "Notify assignee on overdue tasks", "Sends alert notifications when an open task passes its due date.", "task_overdue", "{}", "send_notification", '{"target": "assignee", "message": "Task is past due date — please update status or due date."}', now_iso),
                ("auto-04", "Weekly Sprint Readiness Check-in (Recurring)", "Creates a recurring weekly sprint readiness review task.", "recurring_schedule", json.dumps({"cadence": "weekly", "next_run_date": _d(-1)}), "create_task", '{"title_template": "Weekly Sprint Readiness & Risk Sync", "project_id": "p-erp", "assignee_id": "m-abhrajyoti", "priority": "medium", "estimated_hours": 2, "due_offset_days": 5}', now_iso),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM integration_configs").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT OR IGNORE INTO integration_configs (id, workspace_id, provider, name, config_json, enabled, updated_at)
            VALUES (?, 'ws-axitex', ?, ?, ?, ?, ?)
            """,
            [
                ("int-slack", "slack", "Slack Engineering Alerts", '{"channel": "#axitex-delivery", "webhook_url": ""}', 0, now_iso),
                ("int-teams", "teams", "Microsoft Teams Channel", '{"channel": "Project Delivery", "webhook_url": ""}', 0, now_iso),
                ("int-github", "github", "GitHub Repository Sync", '{"org": "axitex-software", "repo": "axitex-project-hub"}', 1, now_iso),
                ("int-gitlab", "gitlab", "GitLab Merge Requests", '{"group": "axitex", "project": "client-portal"}', 1, now_iso),
                ("int-google", "google", "Google Workspace (Calendar & Drive)", '{"calendar_sync": true, "drive_domain": "drive.google.com"}', 1, now_iso),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM task_git_links").fetchone()[0] == 0:
        cur.execute(
            """
            INSERT OR IGNORE INTO task_git_links (id, workspace_id, task_id, provider, link_type, repo, ref_id, title, url, status, author, created_at)
            VALUES ('git-01', 'ws-axitex', 't-204', 'github', 'pr', 'axitex-software/client-portal', '#142', 'feat(ui): maroon & orange design tokens for onboarding', 'https://github.com/axitex-software/client-portal/pull/142', 'open', 'anik.mandal', ?)
            """,
            (now_iso,),
        )
    if cur.execute("SELECT COUNT(*) FROM task_external_links").fetchone()[0] == 0:
        cur.execute(
            """
            INSERT OR IGNORE INTO task_external_links (id, workspace_id, task_id, provider, link_type, title, url, event_start, event_end, created_by, created_at)
            VALUES ('ext-01', 'ws-axitex', 't-204', 'google', 'drive', 'Crestline UI Tokens & Contrast Audit.gdoc', 'https://docs.google.com/document/d/axitex-ui-tokens-spec', NULL, NULL, 'm-anik', ?)
            """,
            (now_iso,),
        )


def recompute_task_logged_hours(conn: sqlite3.Connection, task_id: str | None) -> None:
    """Recalculate task.logged_hours strictly from submitted + approved timesheets (drafts/returned excluded)."""
    if not task_id:
        return
    total = conn.execute(
        "SELECT COALESCE(SUM(hours), 0) FROM timesheets WHERE task_id = ? AND status IN ('submitted', 'approved')",
        (task_id,),
    ).fetchone()[0]
    conn.execute(
        "UPDATE tasks SET logged_hours = ?, updated_at = ? WHERE id = ?",
        (round(float(total), 2), _utc_now_iso(), task_id),
    )


def recompute_task_rollup(conn: sqlite3.Connection, task_id: str, visited: set[str] | None = None) -> None:
    """Recompute effort-weighted progress from eligible subtasks and checklist items up the parent chain."""
    if not task_id:
        return
    if visited is None:
        visited = set()
    if task_id in visited:
        return
    visited.add(task_id)

    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not task:
        return

    children = rows_to_dicts(
        conn.execute("SELECT id, progress, estimated_hours, status, archived_at FROM tasks WHERE parent_task_id = ?", (task_id,)).fetchall()
    )
    checklist = rows_to_dicts(
        conn.execute("SELECT id, is_done, effort_weight FROM task_checklist_items WHERE task_id = ?", (task_id,)).fetchall()
    )
    new_prog = compute_task_rollup_progress(children, checklist)
    if new_prog is not None:
        conn.execute(
            "UPDATE tasks SET progress = ?, updated_at = ? WHERE id = ?",
            (new_prog, _utc_now_iso(), task_id),
        )

    if task["parent_task_id"]:
        recompute_task_rollup(conn, task["parent_task_id"], visited)


def get_assigned_projects_map(conn: sqlite3.Connection, workspace_id: str | None = None) -> dict[str, list[str]]:
    if workspace_id:
        rows = conn.execute(
            """
            SELECT pm.project_id, pm.member_id
            FROM project_members pm
            JOIN projects p ON p.id = pm.project_id
            WHERE p.workspace_id = ? AND p.archived_at IS NULL
            """,
            (workspace_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT project_id, member_id FROM project_members").fetchall()
    mapping: dict[str, list[str]] = {}
    for r in rows:
        mapping.setdefault(r["member_id"], []).append(r["project_id"])
    return mapping


def get_project_roles_map(conn: sqlite3.Connection, workspace_id: str | None = None) -> dict[str, dict[str, str]]:
    if workspace_id:
        rows = conn.execute(
            """
            SELECT pm.member_id, pm.project_id, pm.project_role
            FROM project_members pm
            JOIN projects p ON p.id = pm.project_id
            WHERE p.workspace_id = ? AND pm.project_role IS NOT NULL AND pm.project_role != ''
            """,
            (workspace_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT member_id, project_id, project_role FROM project_members WHERE project_role IS NOT NULL AND project_role != ''"
        ).fetchall()
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        out.setdefault(r["member_id"], {})[r["project_id"]] = normalize_role_id(r["project_role"])
    return out


def public_member(
    row: sqlite3.Row | dict,
    assigned_map: dict[str, list[str]],
    workspace_role: str | None = None,
    project_roles: dict[str, str] | None = None,
) -> dict:
    d = dict(row)
    has_pw = bool(d.get("password_hash")) or (
        d.get("role_type") == "admin" and bool(get_env_admin_password())
    )
    d.pop("password_hash", None)
    recovery_phone = str(d.pop("recovery_phone", "") or "")
    d.pop("pending_recovery_phone", None)
    d["recovery_phone_verified"] = bool(recovery_phone)
    d["recovery_phone_masked"] = f"•••• {recovery_phone[-4:]}" if recovery_phone else ""
    d["has_password"] = has_pw
    d["is_active"] = bool(d.get("is_active", 1))
    d["assigned_project_ids"] = assigned_map.get(d["id"], [])
    if workspace_role:
        d["workspace_role"] = normalize_role_id(workspace_role)
        d["role_type"] = "admin" if d["workspace_role"] == "admin" else d.get("role_type", "employee")
    if project_roles is not None:
        d["project_roles"] = project_roles
    return d


def authenticate_headers(conn: sqlite3.Connection, headers) -> dict | None:
    from py_app.integrations import authenticate_api_token

    raw_token = ""
    auth_header = headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        raw_token = auth_header[7:].strip()
    elif headers.get("X-API-Key"):
        raw_token = str(headers.get("X-API-Key")).strip()
    if not raw_token:
        return None

    if raw_token.startswith("axk_"):
        tok_info = authenticate_api_token(conn, raw_token)
        if not tok_info:
            return None
        ws_id = tok_info["workspace_id"]
        creator_id = tok_info.get("created_by")
        row = conn.execute("SELECT * FROM team_members WHERE id = ? AND is_active = 1", (creator_id,)).fetchone() if creator_id else None
        if not row:
            row = conn.execute("SELECT * FROM team_members WHERE role_type = 'admin' AND is_active = 1 LIMIT 1").fetchone()
        if not row:
            return None
        assigned_map = get_assigned_projects_map(conn, ws_id)
        proj_roles = get_project_roles_map(conn, ws_id).get(row["id"], {})
        ws_role = get_workspace_role(conn, row["id"], ws_id, row["role_type"])
        user = public_member(row, assigned_map, workspace_role=ws_role, project_roles=proj_roles)
        user["workspace_id"] = ws_id
        user["auth_type"] = "api_token"
        user["api_token_scopes"] = tok_info["scopes"]
        user["permissions"] = get_user_permissions_map(conn, user, ws_id)
        return user

    now_iso = _utc_now_iso()
    row = conn.execute(
        """
        SELECT tm.*, s.active_workspace_id FROM sessions s
        JOIN team_members tm ON tm.id = s.member_id
        WHERE s.token = ? AND s.expires_at > ? AND tm.is_active = 1
        """,
        (raw_token, now_iso),
    ).fetchone()
    if not row:
        return None

    req_ws = str(headers.get("X-Workspace-Id") or "").strip()
    ws_id = req_ws or row["active_workspace_id"]

    wm = conn.execute(
        "SELECT role_id FROM workspace_members WHERE workspace_id = ? AND member_id = ?",
        (ws_id, row["id"]),
    ).fetchone()
    if not wm:
        fallback_wm = conn.execute(
            "SELECT workspace_id, role_id FROM workspace_members WHERE member_id = ? ORDER BY is_default DESC, joined_at ASC LIMIT 1",
            (row["id"],),
        ).fetchone()
        if not fallback_wm:
            return None
        ws_id = fallback_wm["workspace_id"]
        ws_role = fallback_wm["role_id"]
    else:
        ws_role = wm["role_id"]

    assigned_map = get_assigned_projects_map(conn, ws_id)
    proj_roles = get_project_roles_map(conn, ws_id).get(row["id"], {})
    user = public_member(row, assigned_map, workspace_role=ws_role, project_roles=proj_roles)
    user.pop("active_workspace_id", None)
    user["workspace_id"] = ws_id
    user["auth_type"] = "session"
    user["session_token"] = raw_token
    user["permissions"] = get_user_permissions_map(conn, user, ws_id)
    return user


def get_accessible_project_ids(conn: sqlite3.Connection, user: dict, workspace_id: str | None = None) -> set[str]:
    ws_id = workspace_id or user.get("workspace_id") or ""
    if has_permission(conn, user, "project.view_all", ws_id):
        rows = conn.execute(
            "SELECT id FROM projects WHERE workspace_id = ? AND archived_at IS NULL",
            (ws_id,),
        ).fetchall()
        return {r["id"] for r in rows}
    rows = conn.execute(
        """
        SELECT pm.project_id
        FROM project_members pm
        JOIN projects p ON p.id = pm.project_id
        WHERE pm.member_id = ? AND p.workspace_id = ? AND p.archived_at IS NULL
        """,
        (user["id"], ws_id),
    ).fetchall()
    return {r["project_id"] for r in rows}


def get_project_visible_member_ids(conn: sqlite3.Connection, workspace_id: str, project_id: str) -> set[str]:
    rows = conn.execute(
        "SELECT member_id, role_id FROM workspace_members WHERE workspace_id = ?",
        (workspace_id,),
    ).fetchall()
    pm_ids = {
        r["member_id"]
        for r in conn.execute("SELECT member_id FROM project_members WHERE project_id = ?", (project_id,)).fetchall()
    }
    matrix = get_permission_matrix(conn, workspace_id)
    visible: set[str] = set()
    for r in rows:
        rid = normalize_role_id(r["role_id"])
        if rid == "admin" or matrix.get(rid, {}).get("project.view_all") or r["member_id"] in pm_ids:
            visible.add(r["member_id"])
    return visible


def log_activity(
    conn: sqlite3.Connection,
    actor_id: str | None,
    action: str,
    target_type: str,
    target_title: str,
    project_id: str | None = None,
    workspace_id: str | None = None,
) -> None:
    ws_id = workspace_id
    if not ws_id and project_id:
        p = conn.execute("SELECT workspace_id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if p:
            ws_id = p["workspace_id"]
    ws_id = ws_id or ""
    conn.execute(
        """
        INSERT INTO activity_log (id, workspace_id, actor_id, action, target_type, target_title, project_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"a-{uuid.uuid4().hex[:8]}",
            ws_id,
            actor_id,
            action,
            target_type,
            target_title,
            project_id,
            _utc_now_iso(),
        ),
    )


def enrich_task_dict(conn: sqlite3.Connection, task_row: sqlite3.Row | dict) -> dict:
    t = dict(task_row)
    try:
        t["custom_values"] = json.loads(t.get("custom_values_json") or "{}")
    except Exception:
        t["custom_values"] = {}
    chk = conn.execute("SELECT is_done FROM task_checklist_items WHERE task_id = ?", (t["id"],)).fetchall()
    t["checklist_total"] = len(chk)
    t["checklist_done"] = sum(1 for r in chk if r["is_done"])
    t["subtask_count"] = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE parent_task_id = ? AND archived_at IS NULL", (t["id"],)
    ).fetchone()[0]
    t["comment_count"] = conn.execute(
        "SELECT COUNT(*) FROM task_comments WHERE task_id = ? AND deleted_at IS NULL", (t["id"],)
    ).fetchone()[0]
    t["attachment_count"] = conn.execute(
        "SELECT COUNT(*) FROM attachments WHERE task_id = ?", (t["id"],)
    ).fetchone()[0]
    t["git_link_count"] = conn.execute(
        "SELECT COUNT(*) FROM task_git_links WHERE task_id = ?", (t["id"],)
    ).fetchone()[0]
    return t


def compute_portfolio_metrics(
    projects: list[dict],
    tasks: list[dict],
    timesheets: list[dict],
    team: list[dict],
    current_user: dict,
    is_admin_or_all: bool,
    reference_date: date | None = None,
) -> dict:
    today = reference_date or date.today()
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    rolling_dates = [today - timedelta(days=6 - i) for i in range(7)]

    eligible_tasks = [t for t in tasks if is_task_eligible(t)]
    cancelled_tasks_cnt = len(tasks) - len(eligible_tasks)
    actual_timesheets = [ts for ts in timesheets if ts.get("status") in ("approved", "submitted")]

    velocity_series = []
    for d_obj in rolling_dates:
        d_str = d_obj.isoformat()
        day_ts = [ts for ts in actual_timesheets if ts["work_date"] == d_str]
        day_hours = round(sum(float(ts["hours"]) for ts in day_ts), 1)
        billable_hours = round(sum(float(ts["hours"]) for ts in day_ts if ts["billable"]), 1)
        cum_completed = sum(1 for t in eligible_tasks if t["status"] == "completed" and t["due_date"] <= d_str)
        daily_completed = sum(1 for t in eligible_tasks if t["status"] == "completed" and t["due_date"] == d_str)
        velocity_series.append(
            {
                "date": d_str,
                "label": day_names[d_obj.weekday()],
                "hours": day_hours,
                "billable": billable_hours,
                "timesheet_entries": len(day_ts),
                "completed_deliverables": cum_completed,
                "daily_completed": daily_completed,
                "output_index": cum_completed,
            }
        )

    total_tasks = len(eligible_tasks)
    completed_tasks = sum(1 for t in eligible_tasks if t["status"] == "completed")
    in_progress_tasks = sum(1 for t in eligible_tasks if t["status"] == "in_progress")
    in_review_tasks = sum(1 for t in eligible_tasks if t["status"] == "in_review")

    top_elig = [t for t in eligible_tasks if not t.get("parent_task_id")] or eligible_tasks
    weighted_elig = [t for t in top_elig if float(t.get("estimated_hours") or 0) > 0]
    total_est_hrs = sum(float(t["estimated_hours"]) for t in weighted_elig)
    earned_est_hrs = sum((float(t["progress"]) / 100.0) * float(t["estimated_hours"]) for t in weighted_elig)
    effort_weighted_progress_all = (
        round((earned_est_hrs / total_est_hrs) * 100)
        if total_est_hrs > 0
        else (round((completed_tasks / total_tasks) * 100) if total_tasks else 0)
    )

    total_hours = round(sum(float(ts["hours"]) for ts in actual_timesheets), 1)
    approved_hours_total = round(sum(float(ts["hours"]) for ts in timesheets if ts["status"] == "approved"), 1)
    pending_hours_total = round(sum(float(ts["hours"]) for ts in timesheets if ts["status"] == "submitted"), 1)
    draft_hours_total = round(sum(float(ts["hours"]) for ts in timesheets if ts["status"] == "draft"), 1)
    returned_hours_total = round(sum(float(ts["hours"]) for ts in timesheets if ts["status"] == "returned"), 1)
    billable_hours_total = round(sum(float(ts["hours"]) for ts in actual_timesheets if ts["billable"]), 1)
    total_capacity = (
        sum(m["capacity_hours"] for m in team if m.get("is_active", True))
        if is_admin_or_all
        else float(current_user.get("capacity_hours", 40))
    ) or 1
    utilization_pct = min(100, round((total_hours / total_capacity) * 100))

    return {
        "today_date": today.isoformat(),
        "active_projects": len(projects),
        "total_tasks": total_tasks,
        "cancelled_tasks": cancelled_tasks_cnt,
        "completed_tasks": completed_tasks,
        "in_progress_tasks": in_progress_tasks,
        "in_review_tasks": in_review_tasks,
        "completion_rate": round((completed_tasks / total_tasks) * 100) if total_tasks else 0,
        "effort_weighted_progress": effort_weighted_progress_all,
        "effort_weighted_numerator": round(earned_est_hrs, 1),
        "effort_weighted_denominator": round(total_est_hrs, 1),
        "total_hours_logged": total_hours,
        "approved_hours": approved_hours_total,
        "pending_hours": pending_hours_total,
        "draft_hours": draft_hours_total,
        "returned_hours": returned_hours_total,
        "billable_hours": billable_hours_total,
        "billable_ratio": round((billable_hours_total / total_hours) * 100) if total_hours else 0,
        "team_utilization": utilization_pct,
        "velocity_series": velocity_series,
    }


def compute_delta_payload(
    conn: sqlite3.Connection,
    current_user: dict,
    ws_id: str,
    project_id: str | None = None,
) -> dict:
    """Return lightweight changed project summary + portfolio metrics without rebuilding full workspace (#24)."""
    can_view_all = has_permission(conn, current_user, "project.view_all", ws_id)
    accessible_pids = get_accessible_project_ids(conn, current_user, ws_id)

    all_projects = rows_to_dicts(
        conn.execute("SELECT * FROM projects WHERE workspace_id = ? AND archived_at IS NULL", (ws_id,)).fetchall()
    )
    projects = [p for p in all_projects if can_view_all or p["id"] in accessible_pids]
    all_tasks = rows_to_dicts(
        conn.execute("SELECT * FROM tasks WHERE workspace_id = ? AND archived_at IS NULL", (ws_id,)).fetchall()
    )
    tasks = [t for t in all_tasks if can_view_all or t["project_id"] in accessible_pids]
    all_ts = rows_to_dicts(conn.execute("SELECT * FROM timesheets WHERE workspace_id = ?", (ws_id,)).fetchall())
    timesheets = [ts for ts in all_ts if can_view_all or ts["project_id"] in accessible_pids]
    team = rows_to_dicts(
        conn.execute(
            "SELECT tm.* FROM workspace_members wm JOIN team_members tm ON tm.id = wm.member_id WHERE wm.workspace_id = ? AND tm.is_active = 1",
            (ws_id,),
        ).fetchall()
    )
    metrics = compute_portfolio_metrics(projects, tasks, timesheets, team, current_user, can_view_all)

    updated_projects = []
    target_pids = [project_id] if project_id else [p["id"] for p in projects]
    for p in projects:
        if p["id"] in target_pids:
            p_tasks = [t for t in tasks if t["project_id"] == p["id"]]
            p_ts = [ts for ts in timesheets if ts["project_id"] == p["id"]]
            p_allocs = rows_to_dicts(
                conn.execute("SELECT * FROM capacity_allocations WHERE workspace_id = ? AND project_id = ?", (ws_id, p["id"])).fetchall()
            )
            pm = compute_project_metrics(p, p_tasks, p_ts, p_allocs)
            p_copy = dict(p)
            p_copy.update(pm)
            updated_projects.append(p_copy)

    return {"metrics": metrics, "updated_projects": updated_projects}


def compute_workspace_payload(
    conn: sqlite3.Connection,
    current_user: dict,
    workspace_id: str | None = None,
    reference_date: date | None = None,
) -> dict:
    from py_app.integrations import list_api_tokens, list_integrations
    from py_app.mail_service import build_project_inbound_address
    from py_app.notifications import ensure_user_preferences

    ws_id = workspace_id or current_user.get("workspace_id") or ""
    ws_row = conn.execute("SELECT * FROM workspaces WHERE id = ?", (ws_id,)).fetchone()
    current_workspace = dict(ws_row) if ws_row else {"id": ws_id, "slug": "default", "name": "Workspace", "client_name": "", "brand_color": "#8B1E20", "mail_domain": "axitex.local", "settings_json": "{}"}
    try:
        current_workspace["settings"] = json.loads(current_workspace.get("settings_json") or "{}")
    except Exception:
        current_workspace["settings"] = {}

    user_workspaces = rows_to_dicts(
        conn.execute(
            """
            SELECT w.*, wm.role_id, wm.is_default
            FROM workspace_members wm
            JOIN workspaces w ON w.id = wm.workspace_id
            WHERE wm.member_id = ?
            ORDER BY wm.is_default DESC, w.created_at ASC
            """,
            (current_user["id"],),
        ).fetchall()
    )

    is_admin = current_user.get("workspace_role") == "admin" or current_user.get("role_type") == "admin"
    can_view_all_projects = has_permission(conn, current_user, "project.view_all", ws_id)
    can_approve_ts = has_permission(conn, current_user, "timesheet.approve", ws_id)
    can_view_budget = has_permission(conn, current_user, "budget.view", ws_id)
    assigned_map = get_assigned_projects_map(conn, ws_id)
    proj_roles_by_member = get_project_roles_map(conn, ws_id)
    accessible_pids = get_accessible_project_ids(conn, current_user, ws_id)

    raw_team = conn.execute(
        """
        SELECT tm.*, wm.role_id AS workspace_role
        FROM workspace_members wm
        JOIN team_members tm ON tm.id = wm.member_id
        WHERE wm.workspace_id = ?
        ORDER BY tm.is_active DESC, CASE WHEN wm.role_id = 'admin' THEN 0 ELSE 1 END, tm.name
        """,
        (ws_id,),
    ).fetchall()
    team = [
        public_member(
            r,
            assigned_map,
            workspace_role=r["workspace_role"],
            project_roles=proj_roles_by_member.get(r["id"], {}),
        )
        for r in raw_team
    ]

    all_accounts = []
    if has_permission(conn, current_user, "workspace.manage", ws_id) or has_permission(conn, current_user, "admin.manage_users", ws_id):
        all_accounts = rows_to_dicts(
            conn.execute("SELECT id, login_id, name, role, email, initials, avatar_bg, is_active FROM team_members ORDER BY name").fetchall()
        )

    all_projects = rows_to_dicts(
        conn.execute("SELECT * FROM projects WHERE workspace_id = ? AND archived_at IS NULL ORDER BY created_at ASC", (ws_id,)).fetchall()
    )
    archived_projects = rows_to_dicts(
        conn.execute("SELECT id, code, name, client, archived_at, archived_by FROM projects WHERE workspace_id = ? AND archived_at IS NOT NULL ORDER BY archived_at DESC", (ws_id,)).fetchall()
    ) if is_admin else []
    projects = [p for p in all_projects if can_view_all_projects or p["id"] in accessible_pids]

    all_tasks = rows_to_dicts(
        conn.execute("SELECT * FROM tasks WHERE workspace_id = ? AND archived_at IS NULL ORDER BY status, position ASC, due_date ASC", (ws_id,)).fetchall()
    )
    tasks = [t for t in all_tasks if can_view_all_projects or t["project_id"] in accessible_pids]

    checklist_rows = rows_to_dicts(
        conn.execute(
            "SELECT * FROM task_checklist_items WHERE workspace_id = ? ORDER BY position ASC, created_at ASC",
            (ws_id,),
        ).fetchall()
    )
    visible_tids = {t["id"] for t in tasks}
    checklist_items = [ci for ci in checklist_rows if ci["task_id"] in visible_tids]
    chk_by_task: dict[str, list[dict]] = {}
    for ci in checklist_items:
        chk_by_task.setdefault(ci["task_id"], []).append(ci)

    subtasks_by_parent: dict[str, list[str]] = {}
    for t in tasks:
        if t.get("parent_task_id"):
            subtasks_by_parent.setdefault(t["parent_task_id"], []).append(t["id"])

    cmt_counts = {
        r["task_id"]: r["cnt"]
        for r in conn.execute(
            "SELECT task_id, COUNT(*) AS cnt FROM task_comments WHERE workspace_id = ? AND deleted_at IS NULL GROUP BY task_id",
            (ws_id,),
        ).fetchall()
    }
    att_counts = {
        r["task_id"]: r["cnt"]
        for r in conn.execute(
            "SELECT task_id, COUNT(*) AS cnt FROM attachments WHERE workspace_id = ? AND task_id IS NOT NULL GROUP BY task_id",
            (ws_id,),
        ).fetchall()
    }
    git_counts = {
        r["task_id"]: r["cnt"]
        for r in conn.execute(
            "SELECT task_id, COUNT(*) AS cnt FROM task_git_links WHERE workspace_id = ? GROUP BY task_id",
            (ws_id,),
        ).fetchall()
    }

    for t in tasks:
        try:
            t["custom_values"] = json.loads(t.get("custom_values_json") or "{}")
        except Exception:
            t["custom_values"] = {}
        t_chk = chk_by_task.get(t["id"], [])
        t["checklist_total"] = len(t_chk)
        t["checklist_done"] = sum(1 for x in t_chk if x["is_done"])
        t["subtask_count"] = len(subtasks_by_parent.get(t["id"], []))
        t["comment_count"] = int(cmt_counts.get(t["id"], 0))
        t["attachment_count"] = int(att_counts.get(t["id"], 0))
        t["git_link_count"] = int(git_counts.get(t["id"], 0))

    all_timesheets = rows_to_dicts(
        conn.execute("SELECT * FROM timesheets WHERE workspace_id = ? ORDER BY work_date DESC, created_at DESC", (ws_id,)).fetchall()
    )
    timesheets = [
        ts for ts in all_timesheets
        if (
            (can_approve_ts or is_admin or has_permission(conn, current_user, "timesheet.approve", ws_id, ts["project_id"]))
            and (can_view_all_projects or ts["project_id"] in accessible_pids)
        )
        or (ts["member_id"] == current_user["id"] and ts["project_id"] in accessible_pids)
    ]

    all_discussions = rows_to_dicts(
        conn.execute("SELECT * FROM discussions WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 100", (ws_id,)).fetchall()
    )
    discussions = [d for d in all_discussions if can_view_all_projects or d["project_id"] in accessible_pids]

    all_activity = rows_to_dicts(
        conn.execute("SELECT * FROM activity_log WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 40", (ws_id,)).fetchall()
    )
    activity = [
        a for a in all_activity if can_view_all_projects or (a["project_id"] in accessible_pids)
    ][:25]

    pm_by_proj: dict[str, list[str]] = {}
    for mid, pids in assigned_map.items():
        for pid in pids:
            pm_by_proj.setdefault(pid, []).append(mid)

    all_allocations = rows_to_dicts(
        conn.execute(
            "SELECT * FROM capacity_allocations WHERE workspace_id = ? ORDER BY member_id ASC, start_date ASC, created_at ASC",
            (ws_id,),
        ).fetchall()
    )
    if is_admin or has_permission(conn, current_user, "capacity.manage", ws_id):
        allocations = all_allocations
    else:
        allocations = [
            a
            for a in all_allocations
            if a["member_id"] == current_user["id"] and a["project_id"] in accessible_pids
        ]

    custom_fields_by_proj: dict[str, list[dict]] = {}
    workflows_by_proj: dict[str, dict] = {}
    mail_domain = current_workspace.get("mail_domain") or "axitex.local"

    for p in projects:
        pid = p["id"]
        custom_fields_by_proj[pid] = get_project_custom_fields(conn, pid)
        workflows_by_proj[pid] = get_project_workflow(conn, pid, ws_id)

        p_tasks_all = [t for t in tasks if t["project_id"] == pid]
        p_ts = [ts for ts in timesheets if ts["project_id"] == pid]
        p_allocs = [a for a in allocations if a["project_id"] == pid]
        pm = compute_project_metrics(p, p_tasks_all, p_ts, p_allocs)
        p.update(pm)
        p["financial_budget"] = (float(p["financial_budget"]) if p.get("financial_budget") is not None else None) if can_view_budget else None
        p["currency_code"] = p.get("currency_code") or "USD"
        p["inbound_email"] = build_project_inbound_address(p, mail_domain)
        p["member_ids"] = pm_by_proj.get(pid, [])

    metrics = compute_portfolio_metrics(
        projects=projects,
        tasks=tasks,
        timesheets=timesheets,
        team=team,
        current_user=current_user,
        is_admin_or_all=is_admin or can_view_all_projects,
        reference_date=reference_date,
    )

    regional_calendars = rows_to_dicts(
        conn.execute("SELECT * FROM regional_calendars WHERE workspace_id = ? ORDER BY region_code ASC", (ws_id,)).fetchall()
    )
    holidays = rows_to_dicts(
        conn.execute("SELECT * FROM holidays WHERE workspace_id = ? ORDER BY holiday_date ASC", (ws_id,)).fetchall()
    )
    leaves = rows_to_dicts(
        conn.execute("SELECT * FROM member_leaves WHERE workspace_id = ? ORDER BY start_date DESC", (ws_id,)).fetchall()
    )

    capacity_summary = compute_capacity_analytics(
        team=[m for m in team if m.get("is_active", True)] if (is_admin or has_permission(conn, current_user, "capacity.manage", ws_id)) else [m for m in team if m["id"] == current_user["id"]],
        projects=projects,
        allocations=allocations,
        timesheets=timesheets,
        holidays=holidays,
        leaves=leaves,
        regional_calendars=regional_calendars,
        reference_date=reference_date,
    )

    notifications = rows_to_dicts(
        conn.execute(
            "SELECT * FROM notifications WHERE workspace_id = ? AND member_id = ? ORDER BY created_at DESC LIMIT 40",
            (ws_id, current_user["id"]),
        ).fetchall()
    )
    unread_notif_cnt = sum(1 for n in notifications if not n["is_read"])
    notif_prefs = ensure_user_preferences(conn, ws_id, current_user["id"])
    deliveries = rows_to_dicts(
        conn.execute(
            "SELECT id, channel, status, attempts, max_attempts, next_retry_at, last_error, sent_at, created_at FROM notification_deliveries WHERE workspace_id = ? AND member_id = ? ORDER BY created_at DESC LIMIT 20",
            (ws_id, current_user["id"]),
        ).fetchall()
    )

    automations = rows_to_dicts(
        conn.execute("SELECT * FROM automation_rules WHERE workspace_id = ? ORDER BY created_at ASC", (ws_id,)).fetchall()
    )
    for r in automations:
        r["enabled"] = bool(r["enabled"])
    automation_runs = rows_to_dicts(
        conn.execute("SELECT * FROM automation_runs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 25", (ws_id,)).fetchall()
    )

    can_manage_integrations = has_permission(conn, current_user, "integration.manage", ws_id)
    integrations = list_integrations(conn, ws_id)
    webhooks = rows_to_dicts(
        conn.execute("SELECT id, workspace_id, name, url, events_json, enabled, created_by, created_at FROM webhooks WHERE workspace_id = ? ORDER BY created_at DESC", (ws_id,)).fetchall()
    ) if can_manage_integrations else []
    webhook_deliveries = rows_to_dicts(
        conn.execute("SELECT * FROM webhook_deliveries WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20", (ws_id,)).fetchall()
    ) if can_manage_integrations else []
    api_tokens = list_api_tokens(conn, ws_id) if can_manage_integrations else []
    email_outbox = rows_to_dicts(
        conn.execute("SELECT id, to_email, subject, reply_to, status, error, created_at FROM email_outbox WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20", (ws_id,)).fetchall()
    ) if (is_admin or has_permission(conn, current_user, "reports.send", ws_id)) else []
    mail_inbound = rows_to_dicts(
        conn.execute("SELECT * FROM mail_inbound_log WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20", (ws_id,)).fetchall()
    )

    period_locks = rows_to_dicts(
        conn.execute("SELECT * FROM timesheet_period_locks WHERE workspace_id = ? ORDER BY period_start DESC", (ws_id,)).fetchall()
    )
    invites = rows_to_dicts(
        conn.execute("SELECT id, email, name, login_id, role_id, expires_at, accepted_at, created_at FROM user_invites WHERE workspace_id = ? ORDER BY created_at DESC LIMIT 20", (ws_id,)).fetchall()
    ) if has_permission(conn, current_user, "admin.manage_users", ws_id) else []

    return {
        "engine": f"Pure Python {sys.version.split()[0]} + SQLite",
        "currentUser": current_user,
        "currentWorkspace": current_workspace,
        "workspaces": user_workspaces,
        "roles": ROLES,
        "permissionCatalog": PERMISSION_CATALOG,
        "permissionMatrix": get_permission_matrix(conn, ws_id),
        "allAccounts": all_accounts,
        "team": team,
        "projects": projects,
        "archivedProjects": archived_projects,
        "tasks": tasks,
        "checklistItems": checklist_items,
        "customFieldsByProject": custom_fields_by_proj,
        "workflowsByProject": workflows_by_proj,
        "defaultWorkflowStatuses": DEFAULT_WORKFLOW_STATUSES,
        "timesheets": timesheets,
        "periodLocks": period_locks,
        "allocations": allocations,
        "capacity": capacity_summary,
        "regionalCalendars": regional_calendars,
        "holidays": holidays,
        "leaves": leaves,
        "discussions": discussions,
        "activity": activity,
        "notifications": notifications,
        "unreadNotificationCount": unread_notif_cnt,
        "notificationPreferences": notif_prefs,
        "notificationDeliveries": deliveries,
        "automations": automations,
        "automationRuns": automation_runs,
        "integrations": integrations,
        "webhooks": webhooks,
        "webhookDeliveries": webhook_deliveries,
        "apiTokens": api_tokens,
        "emailOutbox": email_outbox,
        "mailInboundLog": mail_inbound,
        "invites": invites,
        "retentionPolicy": get_retention_policy(conn, ws_id),
        "metrics": metrics,
    }
