from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest

from py_app.backups import create_backup, restore_backup


class TestBackupRestore(unittest.TestCase):
    def test_backup_restores_database_and_uploads(self) -> None:
        with tempfile.TemporaryDirectory(prefix="axitex-backup-test-") as root:
            db_path = os.path.join(root, "live.sqlite3")
            uploads_dir = os.path.join(root, "uploads")
            backup_dir = os.path.join(root, "backups")
            os.makedirs(os.path.join(uploads_dir, "ws-test"))
            stored_file = os.path.join(uploads_dir, "ws-test", "spec.txt")

            connection = sqlite3.connect(db_path)
            connection.execute("CREATE TABLE notes (value TEXT NOT NULL)")
            connection.execute("INSERT INTO notes (value) VALUES ('before backup')")
            connection.commit()
            connection.close()
            with open(stored_file, "wb") as file:
                file.write(b"project attachment before backup")

            archive_path = create_backup(db_path, uploads_dir, backup_dir, retention_days=7)

            connection = sqlite3.connect(db_path)
            connection.execute("UPDATE notes SET value = 'after backup'")
            connection.commit()
            connection.close()
            with open(stored_file, "wb") as file:
                file.write(b"changed after backup")

            restored = restore_backup(archive_path, os.path.join(root, "restored"))
            restored_db = sqlite3.connect(restored["database_path"])
            try:
                value = restored_db.execute("SELECT value FROM notes").fetchone()[0]
                integrity = restored_db.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                restored_db.close()

            with open(os.path.join(restored["uploads_dir"], "ws-test", "spec.txt"), "rb") as file:
                restored_file = file.read()
            self.assertEqual(value, "before backup")
            self.assertEqual(integrity, "ok")
            self.assertEqual(restored_file, b"project attachment before backup")
            self.assertEqual(restored["file_count"], 1)


if __name__ == "__main__":
    unittest.main()
