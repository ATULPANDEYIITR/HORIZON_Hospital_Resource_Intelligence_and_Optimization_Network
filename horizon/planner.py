"""Deterministic, reserve-aware, non-binding resource transfer recommendations."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .domain import utc_now


def build_plan(
    hospitals: list[dict[str, Any]],
    inventory: list[dict[str, Any]],
    demands: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a dry-run transfer plan without changing inventory or demand records.

    Higher numeric priority is handled first. Donors are ranked by available
    stock (descending), then stable hospital code and ID. Reserved stock and
    each donor's minimum reserve are never considered transferable.
    """
    hospital_by_id = {hospital["id"]: hospital for hospital in hospitals}
    remaining: dict[tuple[str, str, str], int] = {}
    by_resource: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in inventory:
        key = (item["hospital_id"], item["resource_type"], item["unit"])
        remaining[key] = item["quantity"] - item["reserved"] - item["min_reserve"]
        by_resource[(item["resource_type"], item["unit"])].append(item)

    ordered_demands = sorted(demands, key=lambda item: (-item["priority"], item["created_at"], item["id"]))
    allocations: list[dict[str, Any]] = []
    demand_results: list[dict[str, Any]] = []
    resource_totals: dict[tuple[str, str], dict[str, int]] = {}

    for demand in ordered_demands:
        need = demand["quantity"]
        donors = [
            item for item in by_resource.get((demand["resource_type"], demand["unit"]), [])
            if item["hospital_id"] != demand["hospital_id"]
            and remaining[(item["hospital_id"], item["resource_type"], item["unit"])] > 0
        ]
        donors.sort(key=lambda item: (
            -remaining[(item["hospital_id"], item["resource_type"], item["unit"])],
            hospital_by_id[item["hospital_id"]]["code"],
            item["hospital_id"],
        ))
        allocated = 0
        for donor in donors:
            donor_key = (donor["hospital_id"], donor["resource_type"], donor["unit"])
            moved = min(need, remaining[donor_key])
            if moved <= 0:
                continue
            source = hospital_by_id[donor["hospital_id"]]
            destination = hospital_by_id[demand["hospital_id"]]
            allocations.append({
                "demand_id": demand["id"],
                "resource_type": demand["resource_type"],
                "unit": demand["unit"],
                "quantity": moved,
                "from_hospital_id": source["id"],
                "from_hospital_code": source["code"],
                "to_hospital_id": destination["id"],
                "to_hospital_code": destination["code"],
            })
            remaining[donor_key] -= moved
            need -= moved
            allocated += moved
            if need == 0:
                break
        if need == 0:
            status = "fully_allocated"
        elif allocated:
            status = "partially_allocated"
        else:
            status = "unallocated"
        resource_key = (demand["resource_type"], demand["unit"])
        totals = resource_totals.setdefault(
            resource_key, {"requested_quantity": 0, "allocated_quantity": 0}
        )
        totals["requested_quantity"] += demand["quantity"]
        totals["allocated_quantity"] += allocated
        demand_results.append({
            "demand_id": demand["id"],
            "hospital_id": demand["hospital_id"],
            "hospital_code": hospital_by_id[demand["hospital_id"]]["code"],
            "resource_type": demand["resource_type"],
            "unit": demand["unit"],
            "priority": demand["priority"],
            "requested_quantity": demand["quantity"],
            "allocated_quantity": allocated,
            "unfilled_quantity": need,
            "status": status,
        })

    statuses = ("fully_allocated", "partially_allocated", "unallocated")
    counts = {status: sum(item["status"] == status for item in demand_results) for status in statuses}
    resource_summary = []
    for (resource, unit), totals in sorted(resource_totals.items()):
        requested = totals["requested_quantity"]
        allocated = totals["allocated_quantity"]
        resource_summary.append({
            "resource_type": resource, "unit": unit,
            "requested_quantity": requested, "allocated_quantity": allocated,
            "unfilled_quantity": requested - allocated,
            "fulfillment_rate": round(allocated / requested, 4) if requested else None,
        })
    return {
        "generated_at": utc_now(),
        "planning_method": "deterministic_greedy",
        "is_dry_run": True,
        "resource_summary": resource_summary,
        "demand_count": len(demand_results),
        "fully_allocated_count": counts["fully_allocated"],
        "partially_allocated_count": counts["partially_allocated"],
        "unallocated_count": counts["unallocated"],
        "allocations": allocations,
        "demands": demand_results,
    }
