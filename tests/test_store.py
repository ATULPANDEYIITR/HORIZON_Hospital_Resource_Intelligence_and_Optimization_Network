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

    def test_summary_reports_total_planning_runs_and_audit_events(self):
        self.assertEqual(self.store.summary()["planning_run_count"], 0)
        self.assertEqual(self.store.summary()["audit_event_count"], 1)
        self.store.save_planning_run({
            "generated_at": utc_now(), "demand_count": 0, "unallocated_count": 0,
            "allocations": [], "is_dry_run": True,
        })
        summary = self.store.summary()
        self.assertEqual(summary["planning_run_count"], 1)
        self.assertEqual(summary["audit_event_count"], 2)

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

    def test_inventory_and_demand_changes_are_audited(self):
        self.store.upsert_inventory(
            self.hospital["id"], "oxygen",
            inventory_payload({"quantity": 20, "reserved": 2, "min_reserve": 3, "unit": "cylinders"}),
            utc_now(),
        )
        demand = demand_payload({
            "hospital_id": self.hospital["id"], "resource_type": "oxygen", "quantity": 5
        })
        self.store.create_demand(demand)
        self.store.close_demand(demand["id"])
        events, has_more = self.store.list_audit_events(20, 0)
        event_types = [event["event_type"] for event in events]
        for expected in ("hospital.created", "inventory.upserted", "demand.created", "demand.closed"):
            self.assertIn(expected, event_types)
        self.assertFalse(has_more)
        inventory_event = next(event for event in events if event["event_type"] == "inventory.upserted")
        self.assertEqual(inventory_event["details"]["quantity"], 20)
        self.assertEqual(inventory_event["details"]["reserved"], 2)

    def test_planning_runs_are_saved_and_paginated(self):
        plan = {
            "generated_at": utc_now(), "is_dry_run": True, "demand_count": 2,
            "unallocated_count": 1, "allocations": [{"quantity": 3}], "demands": []
        }
        saved = self.store.save_planning_run(plan)
        self.assertTrue(saved["run_id"])
        fetched = self.store.get_planning_run(saved["run_id"])
        self.assertEqual(fetched["plan"]["run_id"], saved["run_id"])
        self.assertEqual(fetched["plan"]["allocations"][0]["quantity"], 3)
        runs, has_more = self.store.list_planning_runs(1, 0)
        self.assertEqual(len(runs), 1)
        self.assertFalse(has_more)
        events, _ = self.store.list_audit_events(20, 0, "planning.generated")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["entity_id"], saved["run_id"])

    def test_demand_rejects_unknown_hospital(self):
        demand = demand_payload({"hospital_id": "missing", "resource_type": "ventilator", "quantity": 2})
        with self.assertRaises(NotFoundError):
            self.store.create_demand(demand)


if __name__ == "__main__":
    unittest.main()
