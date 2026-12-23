import sqlite3
import tempfile
import unittest
from pathlib import Path

from horizon.backup import create_backup
from horizon.domain import hospital_payload, inventory_payload, utc_now
from horizon.store import Store


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source = self.root / "data" / "horizon.db"
        self.store = Store(str(self.source))
        self.hospital = self.store.create_hospital(
            hospital_payload({"code": "BK-01", "name": "Backup Hospital", "region": "Central"})
        )
        self.store.upsert_inventory(
            self.hospital["id"],
            "oxygen",
            inventory_payload({
                "quantity": 40, "reserved": 5, "min_reserve": 10, "unit": "cylinders"
            }),
            utc_now(),
        )

    def tearDown(self):
        self.store.close()
        self.temporary_directory.cleanup()

    def test_live_database_is_backed_up_and_verified(self):
        destination = self.root / "backups" / "horizon.db"
        result = create_backup(self.source, destination)

        self.assertEqual(result["integrity_check"], "ok")
        self.assertEqual(result["foreign_key_violations"], 0)
        self.assertGreater(result["size_bytes"], 0)
        self.assertTrue(destination.is_file())

        backup_db = sqlite3.connect(str(destination))
        try:
            self.assertEqual(
                backup_db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
            )
            self.assertEqual(
                backup_db.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0], 1
            )
            saved_inventory = backup_db.execute(
                "SELECT quantity, reserved, min_reserve FROM inventory"
            ).fetchone()
            self.assertEqual(saved_inventory, (40, 5, 10))
            self.assertEqual(
                backup_db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 2
            )
        finally:
            backup_db.close()

        # The copied snapshot is independent of later writes to the live database.
        self.store.create_hospital(
            hospital_payload({"code": "BK-02", "name": "Later Hospital", "region": "South"})
        )
        backup_db = sqlite3.connect(str(destination))
        try:
            self.assertEqual(
                backup_db.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0], 1
            )
        finally:
            backup_db.close()

    def test_existing_destination_is_not_overwritten_by_default(self):
        destination = self.root / "existing.db"
        destination.write_text("preserve this file", encoding="utf-8")

        with self.assertRaises(FileExistsError):
            create_backup(self.source, destination)

        self.assertEqual(destination.read_text(encoding="utf-8"), "preserve this file")

    def test_explicit_overwrite_replaces_destination_after_verification(self):
        destination = self.root / "existing.db"
        destination.write_text("old file", encoding="utf-8")

        result = create_backup(self.source, destination, overwrite=True)

        self.assertEqual(result["integrity_check"], "ok")
        backup_db = sqlite3.connect(str(destination))
        try:
            self.assertEqual(
                backup_db.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0], 1
            )
        finally:
            backup_db.close()

    def test_missing_source_is_rejected(self):
        destination = self.root / "missing-source-backup.db"
        with self.assertRaises(FileNotFoundError):
            create_backup(self.root / "missing.db", destination)
        self.assertFalse(destination.exists())

    def test_source_and_destination_must_be_different(self):
        with self.assertRaises(ValueError):
            create_backup(self.source, self.source)


if __name__ == "__main__":
    unittest.main()
