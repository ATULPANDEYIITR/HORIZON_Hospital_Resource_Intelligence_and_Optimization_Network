# HORIZON progress log

## Baseline

- Repository: ATULPANDEYIITR/HORIZON_Hospital_Resource_Intelligence_and_Optimization_Network
- Target branch: main; branch protection was disabled at baseline.
- Baseline commit: 96d9f0f76c9e026fcf100a505798d4eaacc0b5ec.
- Backup reference: the baseline SHA is preserved. The connected GitHub integration does not expose tag creation, so backup-before-agent could not be pushed.
- Access: authenticated as repository owner; GitHub reported admin=true and push=true.
- Baseline files: .gitignore, CMakeLists.txt, README.md, main.cpp, and main.py.
- Baseline behavior: both entry points printed initialization messages; CMake configure/build succeeded. No tests, application API, persistence, CI, or substantive documentation existed.
- Issues and pull requests: none found.
- Fresh clone: blocked because this environment cannot resolve github.com. GitHub API reads and writes remained available.

## Refinement pass: 2026-12-23

- Re-verified current main commit 8a781d4219ec207c2463deaec6cf6d3d081f6187.
- Confirmed GitHub Actions push run 51227737966 completed successfully.
- Added 24-hour idempotency records for hospital and demand creation, with transactionally serialized replay and conflict detection when a key is reused with different data.
- Added /readyz database readiness checks while retaining /healthz for process liveness.
- Updated Docker and Compose health checks to use /readyz.
- Added planning summaries grouped by resource type and unit, with per-resource fulfillment rates.
- Added tests for duplicate request replay, idempotency key conflicts, key validation, readiness, and incompatible unit separation.
- GitHub Actions run 51228967833 passed: Python 3.11, 3.12, 3.13 and C++17 build/CTest all succeeded.
- Python 3.11 log confirms 26 tests passed in 4.275 seconds.
- CI maintenance run 51229213245 passed all five jobs: Python 3.11, 3.12, 3.13, 3.14, and C++17 build/CTest.
- Upgraded actions/checkout and actions/setup-python to Node 24-compatible v7 releases; the Python 3.14 run completed all 26 tests and no longer emitted the Node.js 20 deprecation warning.

## Refinement pass: planning history and audit events

- Starting branch head verified as cb3140e8422d44516de03e33de3a8c31eb3c34c1; administrative and push permissions remain available.
- Added SQLite planning_runs and audit_events tables with query indexes.
- Hospital creation, inventory updates, demand creation/closure, and plan persistence now append event metadata in the same transaction as each operation.
- Added saved dry-run plan snapshots with stable run IDs, detail retrieval, and bounded paginated history.
- Added a read-only audit endpoint with bounded pagination and event-type filtering.
- Extended storage and HTTP tests for audit capture, planning-run persistence, list pagination, and filter validation.
- GitHub Actions run 51230662943 passed all five jobs: Python 3.11, 3.12, 3.13 and 3.14 (29 tests each), plus C++17 build/CTest.
- Added a responsive, self-hosted dashboard for hospital registration, inventory updates, demand creation/closure, dry-run planning, plan history, and activity review.
- The first dashboard CI run 51231278965 exposed a missing static-file handler: the authentication allow-list was present, but root and asset routes returned 404. The failed Python 3.13 and 3.14 jobs captured this regression; no failure was hidden.
- Added the missing allow-listed handler for /, /dashboard, /assets/app.js, and /assets/styles.css. Static files are public so users can enter a token; operational API routes remain bearer-protected.
- Corrected the dashboard counters to use total database counts for planning runs and audit events, rather than bounded recent-history list lengths.
- Added a store-level summary test for planning-run and audit-event totals.
- Docker image inclusion, Node.js syntax validation in CI, and HTTP tests for dashboard delivery and token-protected access are in place.
- Final corrective workflow run 51231564017 passed all six jobs: Python 3.11, 3.12, 3.13, and 3.14 (30 tests per version), C++17 build/CTest, and browser dashboard Node.js syntax plus asset-presence checks.
- Dashboard static assets are allow-listed and served with a restrictive same-origin Content Security Policy; API data endpoints remain bearer-protected on non-loopback listeners.
- The dashboard overview uses database totals for planning runs and audit events, while recent history remains bounded to the latest records.
- The initial dashboard CI regression was recorded in run 51231278965 and fixed before the final successful run; no failing result was hidden.

## Recent refinement commits

- 251f750fe8b6dd8e76e9166cbc061a30066d244b feat: persist planning history and operational audit events
- f2e340e82f9a77d147acccbeda1e24d470cf442e feat: add self-hosted hospital operations dashboard
- c57f9f709711bbe9f7f10c72885f228f8069a1f8 fix: serve dashboard assets and correct overview totals
- 2e9c3ed19a8d6e5e7490d84e4618fafe25f996e fix: report total planning and audit activity counts

## Refinement pass: database backup utility

- Starting main branch head verified as c75e2ca2ac1b9b685ff51c760c07e278fe9b44a9.
- Added `python -m horizon.backup` for consistent SQLite online backups while HORIZON is running, including committed write-ahead-log data.
- The utility opens the source read-only, verifies the completed copy with `PRAGMA integrity_check` and `PRAGMA foreign_key_check`, then publishes the backup only after both checks pass.
- Backup destinations are protected from accidental replacement by default; `--overwrite` is an explicit opt-in and the verified temporary file is atomically moved into place.
- Added tests for live-database snapshots, data independence, integrity, foreign-key validation, destination protection, explicit overwrite, missing source, and source/destination collision.
- Added PowerShell and Linux/macOS commands plus restore cautions. Scheduled and off-site retention, restore automation, and a full disaster-recovery exercise remain out of scope.
- CI verification for this refinement is recorded after the workflow completes.

## Completed work

- [x] Read and push access verified.
- [x] Baseline branch, history, root tree, README, source, and configuration inspected.
- [x] Baseline Python and CMake/C++ commands executed.
- [x] PLAN.md and definition of done committed.
- [x] Standard-library Python JSON API implemented.
- [x] SQLite schema, constraints, indexes, persistence operations, and thread-safe access implemented.
- [x] Hospital registration, inventory updates, demand creation/closure, and summary endpoints implemented.
- [x] Deterministic dry-run planner implemented; reservations and minimum reserves are protected.
- [x] Strict field/type/range validation, duplicate JSON key rejection, 1 MiB body limit, connection timeout, JSON errors, and security headers implemented.
- [x] Bearer authentication required for non-loopback binding.
- [x] C++17 planner demo and CMake/CTest smoke test implemented.
- [x] Python tests added for validation, persistence, planner behavior, and HTTP/security integration.
- [x] GitHub Actions CI added for Python 3.11, 3.12, 3.13 and C++17.
- [x] Dockerfile and Compose configuration added with non-root user, read-only root filesystem, dropped capabilities, loopback port publishing, and persistent data volume.
- [x] README.md, CHANGELOG.md, .env.example, .gitignore, and .dockerignore updated.
- [x] Changes pushed to main through fast-forward commits.
- [x] Local verification passed: 23 Python tests; CMake C++17 build; 1/1 CTest.
- [x] Confirm GitHub Actions workflow result for the implementation commit: run 51227543309 succeeded; all four jobs passed (Python 3.11, 3.12, 3.13, and C++17 build/CTest).
- [ ] Run a true fresh clone and container image build when network/Docker access exists.

## Commits

- 91554b294e8465c0223e5d2995e4e89b3180d561 docs: record HORIZON implementation plan and baseline
- 37767dd14c9bb56a2860aaf52e6f37b66f2e37de feat: implement hospital resource planning service
- ccecdeac73059e11b7b329486466c9bf8c4bb575 test: cover HORIZON validation storage planning and API
- 9adf95596cea87e3ec90b07c16f679f81bab75a chore: add CI deployment configuration and project documentation (GitHub Actions run 51227543309 passed).

## Engineering decisions and limitations

- HORIZON manages aggregate operational resource counts only; it is not a patient record or clinical decision system.
- SQLite and one serialized connection are intended for one service instance and modest workloads. Multi-instance/high-availability deployment needs a managed database.
- The allocation algorithm is a deterministic greedy heuristic, not a global optimizer. It does not model geography, travel time, staff qualifications, cold-chain requirements, or transport costs.
- Optimization is read-only. Real-world transfers require authorized human review and separate operational execution.
- The API does not provide TLS, organization identity, role-based access control, audit retention, or automatic backups. Use a trusted TLS reverse proxy and add these controls before sensitive operational use.
- Docker CLI was not installed; the image could not be built or Compose configuration executed here.
- No deployment credentials or target environment were configured; no live deployment URL exists.
- The backup tag could not be created through the connected GitHub integration; the original SHA remains recorded above.
- A fresh git clone was blocked by DNS resolution. Repository files and commits were verified through GitHub API access.


## Refinement pass: Prometheus operational metrics (2026-12-30)

- Created dedicated branch `feat/prometheus-operational-metrics` from main at `e9643a18b375e146c2c79a9b1f5c9c2c7981cae9`.
- Committed `072e235f2125be44fcfebc02552f9d8acddb75d6` (`feat: expose Prometheus operational metrics`) and verified the branch head through the GitHub API.
- Added `horizon/metrics.py` with thread-safe request counters, a fixed-bucket latency histogram, aggregate database gauges, and Prometheus label escaping.
- Added `GET /metrics`; the existing bearer-token policy protects it whenever an API token is configured.
- Added HTTP integration tests for operational values and authorization, plus formatter tests for bounded labels, histogram output, and escaping.
- Updated README, CHANGELOG, and PLAN to document the endpoint and metric semantics.
- Verification state at this log entry: GitHub Actions validation is pending. No test result is marked as successful until the workflow reports completion.
