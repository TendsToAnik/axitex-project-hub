# Axitex Project Hub

Enterprise project planning, shared project files, capacity management, timesheets, workflows, automations, audit logging, and **Estimate Ai** effort forecasting — served from a **single Python 3 runtime** (`app.py`).

## Runtime Architecture & Ports

The Python HTTP server (`app.py`) owns 100% of the API, authentication/RBAC, Estimate Ai integration, background sweeps, and SQLite database access.

| Service | Default Port | Role |
| --- | --- | --- |
| **Python Engine (`app.py`)** | `5055` (behind proxy) or `3000` (standalone) | Authoritative API + SSR UI + SQLite persistence |
| **Node Reverse Proxy (`server.ts`)** | `3000` | Optional thin proxy forwarding all HTTP traffic to `127.0.0.1:5055` |

### Option 1 — Run Python directly (recommended)

```bash
python app.py --host 127.0.0.1 --port 3000
```

### Option 2 — Run via the thin Node proxy (`3000` -> `5055`)

Requires Node.js 22.18+ (uses native `.ts` execution) and Python 3.11+:

```bash
node server.ts
```

`server.ts` spawns `app.py` on `127.0.0.1:5055` (or attaches if port `5055` is already up) and proxies `http://localhost:3000` to `http://127.0.0.1:5055`.

## First-Run Setup vs. Demo Seeding

- **Production / Clean First Run (default):** Starts with an empty database (`0` accounts) and displays the **First-Run Setup Wizard** to create the real Administrator account and initial Workspace. No hardcoded admin Login ID or demo password ships active by default.
- **Demo Mode:** Set `AXITEX_SEED_DEMO=1` before first startup to seed sample teams, projects, timesheets, and demo workspaces:

  macOS/Linux:
  ```bash
  AXITEX_SEED_DEMO=1 python app.py --host 127.0.0.1 --port 3000
  ```

  Windows PowerShell:
  ```powershell
  $env:AXITEX_SEED_DEMO = "1"
  python app.py --host 127.0.0.1 --port 3000
  Remove-Item Env:AXITEX_SEED_DEMO
  ```

  Windows Command Prompt:
  ```bat
  set AXITEX_SEED_DEMO=1 && python app.py --host 127.0.0.1 --port 3000
  ```

## Environment Variables

- `GEMINI_API_KEY` — Optional key for live Gemini-powered **Estimate Ai** responses (falls back cleanly to local heuristics when unset).
- `AXITEX_DB_PATH` — Optional SQLite database path (defaults to `./axitex_pm.db`).
- `AXITEX_UPLOAD_DIR` — Optional attachment storage directory outside the database (defaults to `./uploads`).
- `AXITEX_BACKUP_DIR` — Optional directory for scheduled ZIP backups (defaults to `backups` beside the database).
- `AXITEX_BACKUP_INTERVAL_HOURS` — Backup interval in hours (defaults to `24`; a backup is created on startup if none is recent).
- `AXITEX_BACKUP_RETENTION_DAYS` — Number of days to retain scheduled backups (defaults to `7`).
- `AXITEX_EOD_NOTIFICATION_HOUR` — Local server hour (0–23) to send missing-update reminders and project-lead EOD summaries (defaults to `17`).
- `AXITEX_SEED_DEMO` — Set to `1` to seed sample demo data on an empty database.
- `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_VERIFY_SERVICE_SID` — Required to send/check SMS recovery codes through a Twilio Verify service. Team members must sign in and verify a recovery phone before using **Forgot password?**. OTPs are managed by Twilio and are never stored by Axitex.

After an SMS password reset succeeds, active workspace administrators receive an in-app security alert. Password recovery requests use generic responses for unknown phone numbers.

Scheduled backups contain a consistent SQLite snapshot and the configured uploads directory. They are stored locally and are not encrypted; restrict access to the backup directory. Restore integrity is covered by the backup restore test in the test suite.

Project EOD reminders and lead-summary emails run daily at the configured local hour. Project members, leads, and authorized project managers can create or edit their own updates for any date up to today from the project's EOD drawer; future-dated updates are not allowed.

### Backend Work Timers

Assigned tasks start a backend-managed work timer when their status changes to `in_progress`. The timer uses the task's `estimated_hours` as its allowance (Fibonacci-sized hour estimates such as 1, 2, 3, 5, 8, and 13 are recommended), counts weekday working time, and has no frontend start, pause, or stop controls. When the allowance is exceeded while progress is below 70%, workspace admins receive the standard in-app/email notification and a web push when subscribed and enabled in notification preferences. The timer sweep runs on server startup and every 60 seconds. Authenticated clients can read timer status from `/api/work-timers` (optionally with `?project_id=<id>`).

## Documentation & Tests

- Formula definitions & edge cases: [docs/FORMULAS.md](docs/FORMULAS.md)
- Run all unit & security/IDOR integration tests:
  ```bash
  python -m unittest discover -s tests -v
  ```
