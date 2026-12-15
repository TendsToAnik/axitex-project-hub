"""Authentication, salted scrypt password hashing, and workspace-aware session tokens."""

from __future__ import annotations

import hashlib
import base64
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

_OTP_RATE_LIMIT_SECRET = secrets.token_bytes(32)
_OTP_RATE_LIMIT_LOCK = threading.Lock()
_OTP_RATE_LIMIT_EVENTS: dict[tuple[str, str, str], list[float]] = {}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class TwilioVerifyError(RuntimeError):
    """Raised when Twilio Verify is unavailable or rejects a request."""


def is_twilio_verify_configured() -> bool:
    return all(
        os.environ.get(key, "").strip()
        for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID")
    )


def normalize_recovery_phone(value: str) -> str | None:
    phone = re.sub(r"[ \t().-]", "", str(value or "").strip())
    return phone if re.fullmatch(r"\+[1-9]\d{7,14}", phone) else None


def _twilio_verify_request(endpoint: str, values: dict[str, str]) -> dict:
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    service_sid = os.environ.get("TWILIO_VERIFY_SERVICE_SID", "").strip()
    if not account_sid or not auth_token or not service_sid:
        raise TwilioVerifyError("SMS recovery is not configured. Contact your workspace administrator.")

    url = f"https://verify.twilio.com/v2/Services/{service_sid}/{endpoint}"
    credential = base64.b64encode(f"{account_sid}:{auth_token}".encode("utf-8")).decode("ascii")
    request = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(values).encode("ascii"),
        headers={"Authorization": f"Basic {credential}", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
        raise TwilioVerifyError("Could not contact the SMS verification service. Try again later.") from exc
    if not isinstance(payload, dict):
        raise TwilioVerifyError("The SMS verification service returned an invalid response.")
    return payload


def send_twilio_verification(phone: str) -> None:
    _twilio_verify_request("Verifications", {"To": phone, "Channel": "sms"})


def check_twilio_verification(phone: str, code: str) -> bool:
    payload = _twilio_verify_request("VerificationCheck", {"To": phone, "Code": code})
    return payload.get("status") == "approved"


def allow_otp_attempt(action: str, phone: str, ip_address: str, limit: int, window_seconds: int = 900) -> bool:
    now = time.monotonic()
    phone_key = hmac.new(_OTP_RATE_LIMIT_SECRET, phone.encode("utf-8"), hashlib.sha256).hexdigest()
    ip_key = hmac.new(_OTP_RATE_LIMIT_SECRET, ip_address.encode("utf-8"), hashlib.sha256).hexdigest()
    with _OTP_RATE_LIMIT_LOCK:
        for key in list(_OTP_RATE_LIMIT_EVENTS):
            recent = [stamp for stamp in _OTP_RATE_LIMIT_EVENTS[key] if now - stamp < window_seconds]
            if recent:
                _OTP_RATE_LIMIT_EVENTS[key] = recent
            else:
                del _OTP_RATE_LIMIT_EVENTS[key]

        phone_attempts = _OTP_RATE_LIMIT_EVENTS.get((action, "phone", phone_key), [])
        ip_attempts = _OTP_RATE_LIMIT_EVENTS.get((action, "ip", ip_key), [])
        if len(phone_attempts) >= limit or len(ip_attempts) >= limit * 3:
            return False
        _OTP_RATE_LIMIT_EVENTS.setdefault((action, "phone", phone_key), []).append(now)
        _OTP_RATE_LIMIT_EVENTS.setdefault((action, "ip", ip_key), []).append(now)
        return True


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"{salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    try:
        salt_hex, key_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(key_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
            dklen=32,
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def get_env_admin_password() -> str:
    return os.environ.get("AXITEX_ADMIN_PASSWORD", "").strip()


def is_demo_seed_enabled() -> bool:
    return os.environ.get("AXITEX_SEED_DEMO", "").strip().lower() in ("1", "true", "yes")


def is_workspace_initialized(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT id, password_hash FROM team_members WHERE role_type = 'admin' AND is_active = 1 LIMIT 1"
    ).fetchone()
    if not row:
        return False
    if get_env_admin_password():
        return True
    return bool(row["password_hash"])


def get_primary_admin_login(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT login_id FROM team_members WHERE role_type = 'admin' AND is_active = 1 ORDER BY id ASC LIMIT 1"
    ).fetchone()
    return row["login_id"] if row else ""


def create_session(conn: sqlite3.Connection, member_id: str, workspace_id: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(hours=24)
    active_ws = workspace_id
    if not active_ws:
        wm = conn.execute(
            "SELECT workspace_id FROM workspace_members WHERE member_id = ? ORDER BY is_default DESC, joined_at ASC LIMIT 1",
            (member_id,),
        ).fetchone()
        active_ws = wm["workspace_id"] if wm else None
    if not active_ws:
        ws = conn.execute("SELECT id FROM workspaces ORDER BY created_at ASC LIMIT 1").fetchone()
        active_ws = ws["id"] if ws else "ws-default"
    conn.execute(
        "INSERT INTO sessions (token, member_id, active_workspace_id, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
        (
            token,
            member_id,
            active_ws,
            expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
            now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ),
    )
    return token


def revoke_session(conn: sqlite3.Connection, auth_header: str) -> None:
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def verify_login(conn: sqlite3.Connection, login_id: str, password: str) -> tuple[sqlite3.Row | None, str | None]:
    row = conn.execute(
        "SELECT * FROM team_members WHERE LOWER(login_id) = ?",
        (login_id.strip().lower(),),
    ).fetchone()
    if not row:
        return None, "Invalid Login ID or password."

    if not row["is_active"]:
        return None, "This account has been deactivated. Contact your workspace administrator."

    env_admin_pw = get_env_admin_password()
    if row["role_type"] == "admin" and env_admin_pw and not row["password_hash"]:
        if hmac.compare_digest(password, env_admin_pw):
            return row, None
        return None, "Invalid Login ID or password."

    if not row["password_hash"]:
        return (
            None,
            "This account does not have a password set yet. Ask your Workspace Admin to configure access.",
        )

    if verify_password(password, row["password_hash"]):
        return row, None
    return None, "Invalid Login ID or password."
