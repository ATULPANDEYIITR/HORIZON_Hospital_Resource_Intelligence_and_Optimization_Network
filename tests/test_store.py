import tempfile
import unittest
from pathlib import Path

from horizon.domain import demand_payload, hospital_payload, inventory_payload, utc_now
from horizon.store import ConflictError, NotFoundError, Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.temporary_directory.name) / "test.db"))
        self.hospital = self.store.create_hospital(
            hospital_payload({"code": "H1", "name": "Central Hospital", "region": "Central"})
        )

    def tearDown(self):
        self.store.close()
        self.temporary_directory.cleanup()

    def test_duplicate_hospital_code_is_conflict(self):
        with self.assertRaises(ConflictError):
            self.store.create_hospital(
                hospital_payload({"code": "H1", "name": "Another Hospital", "region": "Central"})
            )

    def test_inventory_upsert_and_available_summary(self):
        item = inventory_payload({"quantity": 20, "reserved": 3, "min_reserve": 2, "unit": "beds"})
        saved = self.store.upsert_inventory(self.hospital["id"], "icu_bed", item, utc_now())
        self.assertEqual(saved["quantity"], 20)
        self.assertEqual(self.store.summary()["resources"][0]["available"], 15)

    def test_inventory_requires_existing_hospital(self):
        with self.assertRaises(NotFoundError):
            self.store.upsert_inventory("missing", "icu_bed", inventory_payload({"quantity": 1}), utc_now())

    def test_demand_is_stored_and_can_be_closed(self):
        demand = demand_payload({"hospital_id": self.hospital["id"], "resource_type": "ventilator", "quantity": 2})
        self.store.create_demand(demand)
        self.assertEqual(len(self.store.list_demands()), 1)
        closed = self.store.close_demand(demand["id"])
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(self.store.list_demands(), [])

    def test_demand_rejects_unknown_hospital(self):
        demand = demand_payload({"hospital_id": "missing", "resource_type": "ventilator", "quantity": 2})
        with self.assertRaises(NotFoundError):
            self.store.create_demand(demand)


if __name__ == "__main__":
    unittest.main()
