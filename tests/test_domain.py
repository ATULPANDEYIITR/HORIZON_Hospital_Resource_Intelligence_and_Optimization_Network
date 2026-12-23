import unittest

from horizon.domain import ValidationError, demand_payload, hospital_payload, inventory_payload, resource_type


class DomainValidationTests(unittest.TestCase):
    def test_hospital_code_is_normalized(self):
        hospital = hospital_payload({"code": "north-01", "name": "North Hospital", "region": "North"})
        self.assertEqual(hospital["code"], "NORTH-01")
        self.assertTrue(hospital["id"])

    def test_hospital_rejects_unknown_fields(self):
        with self.assertRaises(ValidationError):
            hospital_payload({"code": "N1", "name": "North", "region": "North", "patient_name": "x"})

    def test_resource_type_is_canonical(self):
        self.assertEqual(resource_type("ICU_BED"), "icu_bed")
        with self.assertRaises(ValidationError):
            resource_type("../secret")

    def test_inventory_rejects_boolean_quantity(self):
        with self.assertRaises(ValidationError):
            inventory_payload({"quantity": True})

    def test_inventory_preserves_reserved_and_safety_stock(self):
        with self.assertRaises(ValidationError):
            inventory_payload({"quantity": 10, "reserved": 4, "min_reserve": 7})

    def test_demand_priority_is_bounded(self):
        payload = {"hospital_id": "hospital-1", "resource_type": "icu_bed", "quantity": 2, "priority": 6}
        with self.assertRaises(ValidationError):
            demand_payload(payload)

    def test_demand_defaults_to_medium_priority(self):
        demand = demand_payload({"hospital_id": "h1", "resource_type": "oxygen", "quantity": 3})
        self.assertEqual(demand["priority"], 3)
        self.assertEqual(demand["unit"], "units")


if __name__ == "__main__":
    unittest.main()
