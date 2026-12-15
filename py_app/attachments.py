"""File attachments stored outside SQLite with size/type limits and virus scanning."""

from __future__ import annotations

import base64
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
from datetime import datetime

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB

BLOCKED_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".vbe",
    ".js", ".jse", ".wsf", ".wsh", ".sh", ".dll", ".scr", ".pif",
    ".jar", ".hta", ".cpl", ".msc", ".reg",
}

ALLOWED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg",
    ".pdf", ".txt", ".md", ".csv", ".json", ".xml", ".log",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip",
}

EICAR_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def get_upload_root() -> str:
    env_dir = os.environ.get("AXITEX_UPLOAD_DIR", "").strip()
    if env_dir:
        base = os.path.realpath(env_dir)
    else:
        base = os.path.realpath(os.path.join(ROOT_DIR, "uploads"))
    os.makedirs(base, exist_ok=True)
    return base


def sanitize_filename(raw_name: str) -> str:
    base = os.path.basename(str(raw_name or "attachment").strip())
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    if not cleaned:
        cleaned = "file.bin"
    return cleaned[:120]


def validate_file_limits(filename: str, data: bytes) -> tuple[bool, str | None]:
    if not data:
        return False, "Uploaded file is empty."
    if len(data) > MAX_ATTACHMENT_BYTES:
        return False, f"File exceeds maximum allowed size of {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB."
    _, ext = os.path.splitext(filename.lower())
    if ext in BLOCKED_EXTENSIONS:
        return False, f"File type '{ext}' is blocked by security policy."
    if ext not in ALLOWED_EXTENSIONS:
        allowed_str = ", ".join(sorted(ALLOWED_EXTENSIONS))
        return False, f"Unsupported file extension '{ext or '(none)'}'. Allowed: {allowed_str}."
    return True, None


def scan_bytes_for_malware(filename: str, data: bytes) -> tuple[str, str]:
    """Scan uploaded bytes for malware signatures, disguised executables, and optional ClamAV."""
    if EICAR_SIGNATURE in data:
        return "infected", "EICAR antivirus test signature detected"

    _, ext = os.path.splitext(filename.lower())
    # Detect Windows PE executable ("MZ") or ELF binary ("\\x7fELF") disguised under safe extensions
    if data[:2] == b"MZ" and ext not in (".zip",):
        return "infected", "Disguised Windows PE executable header detected"
    if data[:4] == b"\x7fELF":
        return "infected", "Disguised ELF binary executable detected"

    if ext == ".svg":
        lower_text = data.decode("utf-8", errors="ignore").lower()
        if "<script" in lower_text or "onload=" in lower_text or "onerror=" in lower_text:
            return "infected", "Active script payload detected inside SVG image"

    # Optional system ClamAV scanner if installed on host
    clam_bin = shutil.which("clamscan")
    if clam_bin:
        try:
            with tempfile.NamedTemporaryFile(delete=False) as tf:
                tf.write(data)
                tmp_path = tf.name
            try:
                proc = subprocess.run(
                    [clam_bin, "--no-summary", tmp_path],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if proc.returncode == 1:
                    return "infected", (proc.stdout or proc.stderr or "ClamAV detected threat").strip()[:200]
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
        except Exception:
            pass

    return "clean", "Passed signature, header, and heuristic scan"


def decode_attachment_payload(item: dict) -> tuple[str, str, bytes, str | None]:
    """Decode base64/text attachment payload from JSON API requests."""
    filename = sanitize_filename(item.get("filename") or item.get("name") or "file.txt")
    mime_type = str(item.get("mime_type") or item.get("content_type") or "application/octet-stream").strip()[:120]
    b64 = item.get("content_base64") or item.get("data_base64")
    if b64 is not None:
        raw_str = str(b64).strip()
        if raw_str.startswith("data:") and "," in raw_str:
            header, raw_str = raw_str.split(",", 1)
            if ";" in header and ":" in header:
                mime_type = header.split(":", 1)[1].split(";", 1)[0] or mime_type
        try:
            data = base64.b64decode(raw_str, validate=True)
        except Exception:
            return filename, mime_type, b"", "Invalid base64 attachment encoding."
        return filename, mime_type, data, None
    if "content_text" in item:
        return filename, mime_type or "text/plain", str(item["content_text"]).encode("utf-8"), None
    return filename, mime_type, b"", "Attachment content_base64 or content_text is required."


def save_attachment_file(
    conn: sqlite3.Connection,
    workspace_id: str,
    project_id: str,
    uploader_id: str,
    filename: str,
    mime_type: str,
    data: bytes,
    task_id: str | None = None,
    comment_id: str | None = None,
) -> tuple[dict | None, str | None, int]:
    """Validate, virus-scan, store outside DB, and record attachment metadata."""
    clean_name = sanitize_filename(filename)
    ok_limits, err_msg = validate_file_limits(clean_name, data)
    if not ok_limits:
        return None, err_msg, 400

    scan_status, scan_detail = scan_bytes_for_malware(clean_name, data)
    if scan_status != "clean":
        return None, f"Upload blocked by virus scan: {scan_detail}", 422

    upload_root = get_upload_root()
    ws_dir = os.path.realpath(os.path.join(upload_root, workspace_id))
    if not ws_dir.startswith(upload_root + os.sep) and ws_dir != upload_root:
        return None, "Invalid workspace storage path.", 400
    os.makedirs(ws_dir, exist_ok=True)

    aid = f"att-{uuid.uuid4().hex[:8]}"
    _, ext = os.path.splitext(clean_name.lower())
    stored_name = f"{aid}_{uuid.uuid4().hex[:8]}{ext}"
    dest_path = os.path.realpath(os.path.join(ws_dir, stored_name))
    if not dest_path.startswith(ws_dir + os.sep):
        return None, "Invalid storage destination.", 400

    sha256 = hashlib.sha256(data).hexdigest()
    with open(dest_path, "wb") as fh:
        fh.write(data)

    now_iso = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO attachments
        (id, workspace_id, project_id, task_id, comment_id, uploader_id, original_name, stored_name, mime_type, size_bytes, sha256, scan_status, scan_detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            aid,
            workspace_id,
            project_id,
            task_id,
            comment_id,
            uploader_id,
            clean_name,
            stored_name,
            mime_type or "application/octet-stream",
            len(data),
            sha256,
            scan_status,
            scan_detail,
            now_iso,
        ),
    )
    row = conn.execute("SELECT * FROM attachments WHERE id = ?", (aid,)).fetchone()
    return dict(row) if row else None, None, 201


def resolve_attachment_disk_path(attachment: dict) -> str | None:
    upload_root = get_upload_root()
    ws_dir = os.path.realpath(os.path.join(upload_root, str(attachment["workspace_id"])))
    candidate = os.path.realpath(os.path.join(ws_dir, str(attachment["stored_name"])))
    if not candidate.startswith(ws_dir + os.sep):
        return None
    return candidate


def delete_attachment_record(conn: sqlite3.Connection, attachment: dict) -> None:
    disk_path = resolve_attachment_disk_path(attachment)
    if disk_path and os.path.isfile(disk_path):
        try:
            os.unlink(disk_path)
        except OSError:
            pass
    conn.execute("DELETE FROM attachments WHERE id = ?", (attachment["id"],))
