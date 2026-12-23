"""SQLite persistence layer. All values are parameterized and writes are atomic."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class NotFoundError(LookupError):
    """Raised when a requested record does not exist."""


class ConflictError(ValueError):
    """Raised when a write conflicts with an existing record."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS hospitals (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    region TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inventory (
    hospital_id TEXT NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    resource_type TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    reserved INTEGER NOT NULL CHECK (reserved >= 0),
    min_reserve INTEGER NOT NULL CHECK (min_reserve >= 0),
    unit TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (hospital_id, resource_type),
    CHECK (quantity >= reserved + min_reserve)
);
CREATE TABLE IF NOT EXISTS demands (
    id TEXT PRIMARY KEY,
    hospital_id TEXT NOT NULL REFERENCES hospitals(id),
    resource_type TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    priority INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 5),
    unit TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_demands_open_priority
    ON demands(status, priority DESC, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_inventory_resource
    ON inventory(resource_type, hospital_id);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key TEXT PRIMARY KEY,
    operation TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_events_created
    ON audit_events(created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_type_created
    ON audit_events(event_type, created_at DESC, id DESC);
CREATE TABLE IF NOT EXISTS planning_runs (
    id TEXT PRIMARY KEY,
    generated_at TEXT NOT NULL,
    demand_count INTEGER NOT NULL CHECK (demand_count >= 0),
    allocation_count INTEGER NOT NULL CHECK (allocation_count >= 0),
    unallocated_count INTEGER NOT NULL CHECK (unallocated_count >= 0),
    plan_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_planning_runs_generated
    ON planning_runs(generated_at DESC, id DESC);
"""


class Store:
    """Thread-safe SQLite store backed by one serialized connection."""

    def __init__(self, database_path: str) -> None:
        if not database_path:
            raise ValueError("database_path must not be empty")
        if database_path != ":memory:" and not database_path.startswith("file:"):
            Path(database_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(database_path, timeout=10, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA busy_timeout = 10000")
        if database_path != ":memory:":
            self._connection.execute("PRAGMA journal_mode = WAL")
        with self._connection:
            self._connection.executescript(_SCHEMA)

    def _append_audit_event(
        self, event_type: str, entity_type: str, entity_id: str,
        details: dict[str, Any], created_at: str
    ) -> None:
        """Append operation metadata inside the caller's active transaction."""
        self._connection.execute(
            """INSERT INTO audit_events
               (id, event_type, entity_type, entity_id, details_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (str(uuid.uuid4()), event_type, entity_type, entity_id,
             json.dumps(details, ensure_ascii=False, separators=(",", ":")), created_at),
        )

    def _idempotency_replay(
        self, key: str, operation: str, request_payload: dict[str, Any]
    ) -> dict[str, Any] | None:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(
            timespec="seconds"
        ).replace("+00:00", "Z")
        self._connection.execute(
            "DELETE FROM idempotency_keys WHERE created_at < ?", (cutoff,)
        )
        row = self._connection.execute(
            "SELECT operation, request_hash, response_json FROM idempotency_keys WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return None
        digest = hashlib.sha256(
            json.dumps(request_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if row["operation"] != operation or row["request_hash"] != digest:
            raise ConflictError("Idempotency-Key was already used for a different request.")
        return json.loads(row["response_json"])

    def _save_idempotency(
        self, key: str, operation: str, request_payload: dict[str, Any], response: dict[str, Any]
    ) -> None:
        digest = hashlib.sha256(
            json.dumps(request_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        self._connection.execute(
            """INSERT INTO idempotency_keys
               (idempotency_key, operation, request_hash, response_json, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (key, operation, digest, json.dumps(response, ensure_ascii=False, separators=(",", ":")), created_at),
        )

    def create_hospital(
        self, hospital: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        request_payload = {
            "code": hospital["code"], "name": hospital["name"], "region": hospital["region"]
        }
        with self._lock, self._connection:
            if idempotency_key:
                self._connection.execute("BEGIN IMMEDIATE")
                replay = self._idempotency_replay(idempotency_key, "create_hospital", request_payload)
                if replay is not None:
                    return replay
            try:
                self._connection.execute(
                    "INSERT INTO hospitals (id, code, name, region, created_at) VALUES (?, ?, ?, ?, ?)",
                    (hospital["id"], hospital["code"], hospital["name"], hospital["region"], hospital["created_at"]),
                )
                self._append_audit_event(
                    "hospital.created", "hospital", hospital["id"],
                    {"code": hospital["code"], "region": hospital["region"]}, hospital["created_at"],
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("A hospital with that code already exists.") from exc
            if idempotency_key:
                self._save_idempotency(idempotency_key, "create_hospital", request_payload, hospital)
        return hospital

    def get_hospital(self, hospital_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._connection.execute("SELECT * FROM hospitals WHERE id = ?", (hospital_id,)).fetchone()
        if row is None:
            raise NotFoundError("Hospital not found.")
        return dict(row)

    def list_hospitals(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute("SELECT * FROM hospitals ORDER BY code ASC").fetchall()
        return [dict(row) for row in rows]

    def upsert_inventory(self, hospital_id: str, resource: str, item: dict[str, Any], updated_at: str) -> dict[str, Any]:
        with self._lock, self._connection:
            hospital = self._connection.execute(
                "SELECT code FROM hospitals WHERE id = ?", (hospital_id,)
            ).fetchone()
            if hospital is None:
                raise NotFoundError("Hospital not found.")
            previous = self._connection.execute(
                "SELECT quantity, reserved, min_reserve, unit FROM inventory "
                "WHERE hospital_id = ? AND resource_type = ?", (hospital_id, resource)
            ).fetchone()
            self._connection.execute(
                """INSERT INTO inventory
                   (hospital_id, resource_type, quantity, reserved, min_reserve, unit, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(hospital_id, resource_type) DO UPDATE SET
                     quantity = excluded.quantity,
                     reserved = excluded.reserved,
                     min_reserve = excluded.min_reserve,
                     unit = excluded.unit,
                     updated_at = excluded.updated_at""",
                (hospital_id, resource, item["quantity"], item["reserved"], item["min_reserve"], item["unit"], updated_at),
            )
            row = self._connection.execute(
                "SELECT * FROM inventory WHERE hospital_id = ? AND resource_type = ?", (hospital_id, resource)
            ).fetchone()
            self._append_audit_event(
                "inventory.upserted", "inventory", f"{hospital_id}:{resource}",
                {
                    "hospital_id": hospital_id, "hospital_code": hospital["code"],
                    "resource_type": resource, "unit": item["unit"],
                    "quantity": item["quantity"], "reserved": item["reserved"],
                    "min_reserve": item["min_reserve"],
                    "previous_quantity": previous["quantity"] if previous else None,
                    "previous_unit": previous["unit"] if previous else None,
                },
                updated_at,
            )
        return dict(row)

    def inventory_for_hospital(self, hospital_id: str) -> list[dict[str, Any]]:
        self.get_hospital(hospital_id)
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM inventory WHERE hospital_id = ? ORDER BY resource_type ASC", (hospital_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def list_inventory(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """SELECT i.*, h.code AS hospital_code, h.name AS hospital_name
                   FROM inventory i JOIN hospitals h ON h.id = i.hospital_id
                   ORDER BY i.resource_type ASC, h.code ASC"""
            ).fetchall()
        return [dict(row) for row in rows]

    def create_demand(
        self, demand: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        request_payload = {
            "hospital_id": demand["hospital_id"], "resource_type": demand["resource_type"],
            "quantity": demand["quantity"], "priority": demand["priority"], "unit": demand["unit"]
        }
        with self._lock, self._connection:
            if idempotency_key:
                self._connection.execute("BEGIN IMMEDIATE")
                replay = self._idempotency_replay(idempotency_key, "create_demand", request_payload)
                if replay is not None:
                    return replay
            try:
                self._connection.execute(
                    """INSERT INTO demands
                       (id, hospital_id, resource_type, quantity, priority, unit, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (demand["id"], demand["hospital_id"], demand["resource_type"], demand["quantity"],
                     demand["priority"], demand["unit"], demand["status"], demand["created_at"]),
                )
                self._append_audit_event(
                    "demand.created", "demand", demand["id"],
                    {
                        "hospital_id": demand["hospital_id"], "resource_type": demand["resource_type"],
                        "quantity": demand["quantity"], "priority": demand["priority"], "unit": demand["unit"],
                    },
                    demand["created_at"],
                )
            except sqlite3.IntegrityError as exc:
                raise NotFoundError("Hospital not found.") from exc
            if idempotency_key:
                self._save_idempotency(idempotency_key, "create_demand", request_payload, demand)
        return demand

    def list_demands(self, include_closed: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM demands"
        if not include_closed:
            query += " WHERE status = 'open'"
        query += " ORDER BY priority DESC, created_at ASC, id ASC"
        with self._lock:
            rows = self._connection.execute(query).fetchall()
        return [dict(row) for row in rows]

    def close_demand(self, demand_id: str) -> dict[str, Any]:
        with self._lock, self._connection:
            cursor = self._connection.execute(
                "UPDATE demands SET status = 'closed' WHERE id = ? AND status = 'open'", (demand_id,)
            )
            if cursor.rowcount == 1:
                self._append_audit_event(
                    "demand.closed", "demand", demand_id, {"status": "closed"},
                    datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                )
            if cursor.rowcount == 0:
                exists = self._connection.execute("SELECT 1 FROM demands WHERE id = ?", (demand_id,)).fetchone()
                if exists is None:
                    raise NotFoundError("Demand not found.")
            row = self._connection.execute("SELECT * FROM demands WHERE id = ?", (demand_id,)).fetchone()
        return dict(row)

    def planning_snapshot(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        with self._lock:
            hospitals = self._connection.execute("SELECT * FROM hospitals ORDER BY code ASC").fetchall()
            inventory = self._connection.execute(
                "SELECT * FROM inventory ORDER BY resource_type ASC, hospital_id ASC"
            ).fetchall()
            demands = self._connection.execute(
                "SELECT * FROM demands WHERE status = 'open' ORDER BY priority DESC, created_at ASC, id ASC"
            ).fetchall()
        return ([dict(row) for row in hospitals], [dict(row) for row in inventory], [dict(row) for row in demands])

    def summary(self) -> dict[str, Any]:
        with self._lock:
            hospital_count = self._connection.execute("SELECT COUNT(*) FROM hospitals").fetchone()[0]
            open_demands = self._connection.execute(
                "SELECT COUNT(*) FROM demands WHERE status = 'open'"
            ).fetchone()[0]
            planning_run_count = self._connection.execute(
                "SELECT COUNT(*) FROM planning_runs"
            ).fetchone()[0]
            audit_event_count = self._connection.execute(
                "SELECT COUNT(*) FROM audit_events"
            ).fetchone()[0]
            resource_rows = self._connection.execute(
                """SELECT resource_type, unit, SUM(quantity) AS quantity,
                          SUM(reserved) AS reserved, SUM(min_reserve) AS min_reserve
                   FROM inventory GROUP BY resource_type, unit ORDER BY resource_type, unit"""
            ).fetchall()
        resources = []
        for row in resource_rows:
            item = dict(row)
            item["available"] = item["quantity"] - item["reserved"] - item["min_reserve"]
            resources.append(item)
        return {
            "hospital_count": hospital_count,
            "open_demand_count": open_demands,
            "planning_run_count": planning_run_count,
            "audit_event_count": audit_event_count,
            "resources": resources,
        }

    def save_planning_run(self, plan: dict[str, Any]) -> dict[str, Any]:
        """Persist a read-only optimizer result and append its audit event atomically."""
        run_id = str(uuid.uuid4())
        saved_plan = dict(plan)
        saved_plan["run_id"] = run_id
        generated_at = str(plan["generated_at"])
        demand_count = int(plan.get("demand_count", 0))
        allocation_count = len(plan.get("allocations", []))
        unallocated_count = int(plan.get("unallocated_count", 0))
        with self._lock, self._connection:
            self._connection.execute(
                """INSERT INTO planning_runs
                   (id, generated_at, demand_count, allocation_count, unallocated_count, plan_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (run_id, generated_at, demand_count, allocation_count, unallocated_count,
                 json.dumps(saved_plan, ensure_ascii=False, separators=(",", ":"))),
            )
            self._append_audit_event(
                "planning.generated", "planning_run", run_id,
                {"demand_count": demand_count, "allocation_count": allocation_count,
                 "unallocated_count": unallocated_count, "is_dry_run": True},
                generated_at,
            )
        return saved_plan

    def get_planning_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._connection.execute(
                "SELECT id, generated_at, plan_json FROM planning_runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise NotFoundError("Planning run not found.")
        return {"id": row["id"], "generated_at": row["generated_at"], "plan": json.loads(row["plan_json"])}

    def list_planning_runs(self, limit: int, offset: int) -> tuple[list[dict[str, Any]], bool]:
        with self._lock:
            rows = self._connection.execute(
                """SELECT id, generated_at, demand_count, allocation_count, unallocated_count
                   FROM planning_runs ORDER BY generated_at DESC, id DESC LIMIT ? OFFSET ?""",
                (limit + 1, offset),
            ).fetchall()
        return [dict(row) for row in rows[:limit]], len(rows) > limit

    def list_audit_events(
        self, limit: int, offset: int, event_type: str | None = None
    ) -> tuple[list[dict[str, Any]], bool]:
        with self._lock:
            if event_type:
                rows = self._connection.execute(
                    """SELECT id, event_type, entity_type, entity_id, details_json, created_at
                       FROM audit_events WHERE event_type = ?
                       ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""",
                    (event_type, limit + 1, offset),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    """SELECT id, event_type, entity_type, entity_id, details_json, created_at
                       FROM audit_events ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""",
                    (limit + 1, offset),
                ).fetchall()
        events = []
        for row in rows[:limit]:
            event = dict(row)
            event["details"] = json.loads(event.pop("details_json"))
            events.append(event)
        return events, len(rows) > limit

    def is_ready(self) -> bool:
        """Return whether the database schema is reachable and queryable."""
        try:
            with self._lock:
                self._connection.execute("SELECT 1 FROM hospitals LIMIT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def close(self) -> None:
        with self._lock:
            self._connection.close()
