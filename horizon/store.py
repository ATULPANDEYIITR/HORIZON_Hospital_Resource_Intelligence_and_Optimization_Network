"""SQLite persistence layer. All values are parameterized and writes are atomic."""

from __future__ import annotations

import sqlite3
import threading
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

    def create_hospital(self, hospital: dict[str, Any]) -> dict[str, Any]:
        try:
            with self._lock, self._connection:
                self._connection.execute(
                    "INSERT INTO hospitals (id, code, name, region, created_at) VALUES (?, ?, ?, ?, ?)",
                    (hospital["id"], hospital["code"], hospital["name"], hospital["region"], hospital["created_at"]),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("A hospital with that code already exists.") from exc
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
            exists = self._connection.execute("SELECT 1 FROM hospitals WHERE id = ?", (hospital_id,)).fetchone()
            if exists is None:
                raise NotFoundError("Hospital not found.")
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

    def create_demand(self, demand: dict[str, Any]) -> dict[str, Any]:
        try:
            with self._lock, self._connection:
                self._connection.execute(
                    """INSERT INTO demands
                       (id, hospital_id, resource_type, quantity, priority, unit, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (demand["id"], demand["hospital_id"], demand["resource_type"], demand["quantity"],
                     demand["priority"], demand["unit"], demand["status"], demand["created_at"]),
                )
        except sqlite3.IntegrityError as exc:
            raise NotFoundError("Hospital not found.") from exc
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
        return {"hospital_count": hospital_count, "open_demand_count": open_demands, "resources": resources}

    def close(self) -> None:
        with self._lock:
            self._connection.close()
