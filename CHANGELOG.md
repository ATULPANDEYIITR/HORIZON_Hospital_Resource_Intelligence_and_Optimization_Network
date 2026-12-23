# Changelog

All notable project changes are recorded here.

## 1.0.0 - 2026-12-23 (unreleased)

### Added

- Standard-library Python JSON API for hospital, inventory, and demand management.
- SQLite persistence with foreign keys, constraints, indexes, and thread-safe access.
- Deterministic dry-run allocation planner that protects reserved and minimum-reserve stock.
- Strict request validation, duplicate-key rejection, body-size limits, JSON errors, and bearer authentication for non-loopback deployments.
- Python domain, storage, planner, and HTTP integration tests.
- C++17 resource planning demonstration and CMake/CTest smoke test.
- GitHub Actions CI, Docker image, Compose deployment, environment template, and expanded documentation.
