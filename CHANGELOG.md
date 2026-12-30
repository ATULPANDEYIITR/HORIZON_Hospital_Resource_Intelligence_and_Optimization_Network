# Changelog

 
## Unreleased

- Expose a bearer-protected Prometheus metrics endpoint with bounded HTTP labels, response-time histograms, and aggregate hospital/resource gauges; add API and formatter tests.
- Run the full Python test suite on a Windows GitHub Actions runner to verify the PowerShell-oriented backup workflow across operating systems.
- Add an on-demand SQLite online-backup command with integrity and foreign-key verification, atomic publication, explicit overwrite control, and regression tests.
- Persist dry-run planning snapshots and expose paginated planning-run history.
- Record hospital, inventory, demand, and planning operations in an application-level audit event ledger.
- Add bounded, filterable audit and planning-history read endpoints with tests.
- Add a responsive same-origin dashboard for hospital registration, inventory, demand, planning, history, and activity workflows.
- Expose total planning-run and audit-event counts in the summary API for accurate dashboard metrics.
- Serve only allow-listed static assets with a restrictive Content Security Policy and no external frontend dependencies.
- Include dashboard assets in Docker and add Node.js syntax and HTTP delivery checks to CI.

- Add transactionally persisted, 24-hour idempotency keys for hospital and demand creation.
- Add a database readiness endpoint and use it in Docker health checks.
- Add planning summaries grouped by resource type and unit to avoid misleading cross-unit totals.
- Expand API and planner tests for retries, key conflicts, readiness, and unit-safe metrics.
- Upgrade GitHub Actions to current Node 24-compatible major releases and add Python 3.14 CI coverage.
- Add per-job timeouts and cancel superseded CI runs on the same branch.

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
