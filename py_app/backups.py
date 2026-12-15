"""Scheduled, local backups of the SQLite database and uploaded files."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath

from py_app.attachments import get_upload_root

LOGGER = logging.getLogger(__name__)
BACKUP_PREFIX = "axitex-backup-"
BACKUP_LOCK = threading.Lock()


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _backup_directory(db_path: str, backup_dir: str | None) -> str:
    configured = backup_dir or os.environ.get("AXITEX_BACKUP_DIR", "").strip()
    if configured:
        return os.path.realpath(os.path.abspath(configured))
    return os.path.join(os.path.dirname(os.path.realpath(os.path.abspath(db_path))), "backups")


def _ensure_backup_paths(db_path: str, upload_dir: str | None, backup_dir: str | None) -> tuple[str, str]:
    resolved_db = os.path.realpath(os.path.abspath(db_path))
    if not os.path.isfile(resolved_db):
        raise FileNotFoundError(f"Database file not found: {resolved_db}")

    resolved_uploads = os.path.realpath(os.path.abspath(upload_dir)) if upload_dir else ""
    destination = _backup_directory(resolved_db, backup_dir)
    if resolved_uploads:
        try:
            inside_uploads = os.path.commonpath((destination, resolved_uploads)) == resolved_uploads
        except ValueError:
            inside_uploads = False
        if inside_uploads:
            raise ValueError("Backup directory cannot be inside the uploads directory.")
    if destination == resolved_db or (resolved_uploads and destination == resolved_uploads):
        raise ValueError("Backup directory must be separate from the database and uploads directory.")
    os.makedirs(destination, exist_ok=True)
    return resolved_uploads, destination


def _snapshot_database(db_path: str, snapshot_path: str) -> None:
    source = sqlite3.connect(db_path, timeout=30)
    target = sqlite3.connect(snapshot_path)
    try:
        source.execute("PRAGMA busy_timeout = 30000")
        source.backup(target)
        integrity = target.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Database backup integrity check failed: {integrity[0] if integrity else 'no result'}")
    finally:
        target.close()
        source.close()


def _add_upload_files(archive: zipfile.ZipFile, upload_dir: str) -> dict[str, str]:
    hashes: dict[str, str] = {}
    if not upload_dir or not os.path.isdir(upload_dir):
        return hashes

    for current_dir, directories, filenames in os.walk(upload_dir, followlinks=False):
        for directory in directories:
            if os.path.islink(os.path.join(current_dir, directory)):
                raise ValueError(f"Upload directory contains an unsupported symbolic link: {directory}")
        for filename in filenames:
            source_path = os.path.join(current_dir, filename)
            if os.path.islink(source_path):
                raise ValueError(f"Upload directory contains an unsupported symbolic link: {filename}")
            relative = os.path.relpath(source_path, upload_dir).replace(os.sep, "/")
            archive_name = f"uploads/{relative}"
            digest = hashlib.sha256()
            with open(source_path, "rb") as source, archive.open(archive_name, "w") as target:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    target.write(chunk)
                    digest.update(chunk)
            hashes[archive_name] = digest.hexdigest()
    return hashes


def _retention_days(value: int | None) -> int:
    if value is not None:
        days = int(value)
    else:
        days = int(os.environ.get("AXITEX_BACKUP_RETENTION_DAYS", "7"))
    if days < 1:
        raise ValueError("Backup retention must be at least one day.")
    return days


def _prune_backups(backup_dir: str, retention_days: int) -> None:
    cutoff = time.time() - retention_days * 86400
    for filename in os.listdir(backup_dir):
        if not filename.startswith(BACKUP_PREFIX) or not filename.endswith(".zip"):
            continue
        path = os.path.join(backup_dir, filename)
        if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
            os.unlink(path)


def create_backup(
    db_path: str | None = None,
    upload_dir: str | None = None,
    backup_dir: str | None = None,
    retention_days: int | None = None,
) -> str:
    """Create an atomic ZIP backup and return its path."""
    if db_path is None:
        from py_app.db import DB_PATH

        db_path = DB_PATH
    if upload_dir is None:
        upload_dir = get_upload_root()
    resolved_uploads, destination = _ensure_backup_paths(db_path, upload_dir, backup_dir)
    keep_days = _retention_days(retention_days)
    with BACKUP_LOCK:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        final_path = os.path.join(destination, f"{BACKUP_PREFIX}{timestamp}.zip")
        temporary_path = final_path + ".tmp"
        try:
            with tempfile.TemporaryDirectory(prefix="axitex-db-snapshot-") as temp_dir:
                snapshot_path = os.path.join(temp_dir, "database.sqlite3")
                _snapshot_database(db_path, snapshot_path)
                hashes = {"database.sqlite3": _sha256_file(snapshot_path)}
                with zipfile.ZipFile(temporary_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    archive.write(snapshot_path, "database.sqlite3")
                    if resolved_uploads:
                        hashes.update(_add_upload_files(archive, resolved_uploads))
                    manifest = {
                        "format_version": 1,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "database_name": os.path.basename(db_path),
                        "sha256": hashes,
                    }
                    archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
            os.replace(temporary_path, final_path)
            _prune_backups(destination, keep_days)
            LOGGER.info("Created Axitex backup: %s", final_path)
            return final_path
        except Exception:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
            raise


def _safe_archive_name(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/"):
        return False
    path = PurePosixPath(name)
    if any(part in ("", ".", "..") for part in path.parts) or ":" in path.parts[0]:
        return False
    return name == "database.sqlite3" or name.startswith("uploads/")


def restore_backup(backup_path: str, destination_dir: str) -> dict:
    """Restore a backup into a new, empty directory and verify its file hashes."""
    destination = os.path.realpath(os.path.abspath(destination_dir))
    os.makedirs(destination, exist_ok=True)
    if os.listdir(destination):
        raise ValueError("Restore destination must be empty.")

    with zipfile.ZipFile(backup_path, "r") as archive:
        members = archive.infolist()
        names = [member.filename for member in members]
        if len(names) != len(set(names)) or "manifest.json" not in names:
            raise ValueError("Backup archive has missing or duplicate entries.")

        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        hashes = manifest.get("sha256")
        if manifest.get("format_version") != 1 or not isinstance(hashes, dict):
            raise ValueError("Unsupported or invalid backup manifest.")
        expected_names = set(hashes) | {"manifest.json"}
        if set(names) != expected_names or "database.sqlite3" not in hashes:
            raise ValueError("Backup contents do not match the manifest.")

        for member in members:
            if member.filename == "manifest.json":
                continue
            mode = member.external_attr >> 16
            if stat.S_ISLNK(mode) or not _safe_archive_name(member.filename):
                raise ValueError(f"Unsafe backup archive entry: {member.filename}")
            target_path = os.path.realpath(os.path.join(destination, *PurePosixPath(member.filename).parts))
            if os.path.commonpath((destination, target_path)) != destination:
                raise ValueError(f"Backup entry escapes restore destination: {member.filename}")
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            with archive.open(member, "r") as source, open(target_path, "wb") as target:
                shutil.copyfileobj(source, target)

    for archive_name, expected_hash in hashes.items():
        if archive_name != "database.sqlite3" and not archive_name.startswith("uploads/"):
            raise ValueError(f"Invalid manifest path: {archive_name}")
        restored_path = os.path.join(destination, *PurePosixPath(archive_name).parts)
        if not os.path.isfile(restored_path) or _sha256_file(restored_path) != expected_hash:
            raise ValueError(f"Restored file failed checksum validation: {archive_name}")

    database_path = os.path.join(destination, "database.sqlite3")
    connection = sqlite3.connect(database_path)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError("Restored database failed SQLite integrity_check.")
    finally:
        connection.close()

    return {
        "database_path": database_path,
        "uploads_dir": os.path.join(destination, "uploads"),
        "file_count": len(hashes) - 1,
    }


def _backup_interval_seconds() -> int:
    hours = float(os.environ.get("AXITEX_BACKUP_INTERVAL_HOURS", "24"))
    if hours <= 0:
        raise ValueError("AXITEX_BACKUP_INTERVAL_HOURS must be greater than zero.")
    return max(1, int(hours * 3600))


def _latest_backup_mtime(backup_dir: str) -> float | None:
    if not os.path.isdir(backup_dir):
        return None
    paths = [
        os.path.join(backup_dir, filename)
        for filename in os.listdir(backup_dir)
        if filename.startswith(BACKUP_PREFIX) and filename.endswith(".zip")
    ]
    return max((os.path.getmtime(path) for path in paths if os.path.isfile(path)), default=None)


def start_backup_scheduler(upload_dir: str) -> tuple[threading.Thread, threading.Event]:
    """Start an immediate-then-periodic backup worker."""
    from py_app.db import DB_PATH

    interval = _backup_interval_seconds()
    stop_event = threading.Event()
    backup_dir = _backup_directory(DB_PATH, None)

    def run() -> None:
        while not stop_event.is_set():
            try:
                latest = _latest_backup_mtime(backup_dir)
                wait_seconds = interval - (time.time() - latest) if latest is not None else 0
                if wait_seconds > 0:
                    if stop_event.wait(wait_seconds):
                        return
                    continue
                create_backup(upload_dir=upload_dir)
                wait_seconds = interval
            except Exception:
                LOGGER.exception("Scheduled Axitex backup failed; will retry in one hour.")
                wait_seconds = min(interval, 3600)
            if stop_event.wait(wait_seconds):
                return

    thread = threading.Thread(target=run, name="axitex-backup-scheduler", daemon=True)
    thread.start()
    return thread, stop_event
