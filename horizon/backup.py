"""Create a consistent, verified SQLite backup of a HORIZON database."""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import Any


def create_backup(
    source_path: str | Path,
    destination_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Back up a live SQLite database and verify the completed copy.

    SQLite's online backup API includes committed data in the WAL journal.
    The destination is published only after integrity and foreign-key checks pass.
    Existing destinations are never replaced unless overwrite=True is explicit.
    """
    source_candidate = Path(source_path).expanduser()
    if not source_candidate.is_file():
        raise FileNotFoundError(f"Source database does not exist or is not a file: {source_candidate}")
    source = source_candidate.resolve(strict=True)

    destination_candidate = Path(destination_path).expanduser()
    if destination_candidate.name in ("", ".", ".."):
        raise ValueError("A destination file name is required.")
    destination_candidate.parent.mkdir(parents=True, exist_ok=True)
    destination = destination_candidate.parent.resolve() / destination_candidate.name

    if source == destination:
        raise ValueError("Source and destination must be different files.")
    if destination.exists() or destination.is_symlink():
        if not overwrite:
            raise FileExistsError(f"Backup destination already exists: {destination}")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=str(destination.parent)
    )
    os.close(descriptor)
    temporary = Path(temporary_name)

    try:
        source_uri = source.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True, timeout=10)) as source_db:
            with closing(sqlite3.connect(str(temporary), timeout=10)) as destination_db:
                source_db.execute("PRAGMA busy_timeout = 10000")
                source_db.backup(destination_db, pages=256, sleep=0.05)

                integrity_rows = destination_db.execute("PRAGMA integrity_check").fetchall()
                if integrity_rows != [("ok",)]:
                    details = "; ".join(str(row[0]) for row in integrity_rows[:10])
                    raise RuntimeError(f"SQLite backup integrity check failed: {details}")

                foreign_key_violations = destination_db.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()
                if foreign_key_violations:
                    raise RuntimeError(
                        "SQLite backup contains foreign-key violations: "
                        f"{len(foreign_key_violations)}"
                    )

        os.chmod(temporary, 0o600)
        file_descriptor = os.open(temporary, os.O_RDONLY)
        try:
            os.fsync(file_descriptor)
        finally:
            os.close(file_descriptor)

        if overwrite:
            os.replace(temporary, destination)
        else:
            # A same-directory hard link publishes atomically without replacing
            # a destination created by another process after the initial check.
            os.link(temporary, destination)
            temporary.unlink()

        return {
            "source": str(source),
            "destination": str(destination),
            "size_bytes": destination.stat().st_size,
            "integrity_check": "ok",
            "foreign_key_violations": 0,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        }
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create and verify a consistent SQLite backup of HORIZON."
    )
    parser.add_argument(
        "--source",
        default=os.environ.get("HORIZON_DB_PATH", "./data/horizon.db"),
        help="source database path (default: HORIZON_DB_PATH or ./data/horizon.db)",
    )
    parser.add_argument(
        "--destination",
        required=True,
        help="new backup file path",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace an existing destination only after the new backup passes verification",
    )
    arguments = parser.parse_args(argv)

    try:
        result = create_backup(
            arguments.source,
            arguments.destination,
            overwrite=arguments.overwrite,
        )
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
