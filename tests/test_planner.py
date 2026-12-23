import unittest

from horizon.planner import build_plan


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.hospitals = [
            {"id": "a", "code": "A", "name": "Alpha"},
            {"id": "b", "code": "B", "name": "Beta"},
            {"id": "c", "code": "C", "name": "Central"},
        ]
        self.inventory = [
            {"hospital_id": "a", "resource_type": "icu_bed", "quantity": 12, "reserved": 1, "min_reserve": 1, "unit": "beds"},
            {"hospital_id": "b", "resource_type": "icu_bed", "quantity": 8, "reserved": 1, "min_reserve": 1, "unit": "beds"},
            {"hospital_id": "c", "resource_type": "icu_bed", "quantity": 40, "reserved": 0, "min_reserve": 0, "unit": "beds"},
        ]
        self.demands = [
            {"id": "low", "hospital_id": "c", "resource_type": "icu_bed", "quantity": 4, "priority": 2, "unit": "beds", "created_at": "2026-01-02"},
            {"id": "high", "hospital_id": "c", "resource_type": "icu_bed", "quantity": 12, "priority": 5, "unit": "beds", "created_at": "2026-01-01"},
        ]

    def test_priority_and_reserve_rules_are_applied(self):
        plan = build_plan(self.hospitals, self.inventory, self.demands)
        self.assertEqual(plan["demands"][0]["demand_id"], "high")
        self.assertEqual(plan["demands"][0]["allocated_quantity"], 12)
        self.assertEqual(plan["demands"][1]["allocated_quantity"], 4)
        self.assertEqual(plan["demands"][1]["unfilled_quantity"], 0)
        self.assertEqual(sum(item["quantity"] for item in plan["allocations"]), 16)
        self.assertTrue(plan["is_dry_run"])

    def test_destination_stock_is_never_used_as_a_donor(self):
        plan = build_plan(self.hospitals, self.inventory, [self.demands[0]])
        self.assertTrue(all(item["from_hospital_id"] != "c" for item in plan["allocations"]))

    def test_incompatible_units_are_not_combined(self):
        inventory = [dict(self.inventory[0], unit="shifts")]
        plan = build_plan(self.hospitals, inventory, [self.demands[0]])
        self.assertEqual(plan["demands"][0]["status"], "unallocated")

    def test_plan_does_not_mutate_source_data(self):
        before = [row.copy() for row in self.inventory]
        build_plan(self.hospitals, self.inventory, self.demands)
        self.assertEqual(self.inventory, before)

    def test_resource_summary_keeps_incompatible_units_separate(self):
        inventory = [
            {"hospital_id": "a", "resource_type": "icu_bed", "quantity": 12,
             "reserved": 1, "min_reserve": 1, "unit": "beds"},
            {"hospital_id": "b", "resource_type": "oxygen", "quantity": 8,
             "reserved": 1, "min_reserve": 1, "unit": "cylinders"},
        ]
        demands = [
            {"id": "beds-1", "hospital_id": "c", "resource_type": "icu_bed",
             "quantity": 12, "priority": 5, "unit": "beds", "created_at": "2026-01-01"},
            {"id": "oxygen-1", "hospital_id": "c", "resource_type": "oxygen",
             "quantity": 4, "priority": 4, "unit": "cylinders", "created_at": "2026-01-01"},
        ]
        plan = build_plan(self.hospitals, inventory, demands)
        self.assertEqual(plan["planning_method"], "deterministic_greedy")
        self.assertEqual(len(plan["resource_summary"]), 2)
        self.assertEqual(plan["resource_summary"][0]["unit"], "beds")
        self.assertEqual(plan["resource_summary"][0]["allocated_quantity"], 10)
        self.assertEqual(plan["resource_summary"][0]["unfilled_quantity"], 2)
        self.assertEqual(plan["resource_summary"][0]["fulfillment_rate"], 0.8333)
        self.assertEqual(plan["resource_summary"][1]["unit"], "cylinders")
        self.assertEqual(plan["resource_summary"][1]["allocated_quantity"], 4)

    def test_empty_plan_is_valid(self):
        plan = build_plan([], [], [])
        self.assertEqual(plan["demand_count"], 0)
        self.assertEqual(plan["allocations"], [])


if __name__ == "__main__":
    unittest.main()
