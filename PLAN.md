# HORIZON implementation plan

## Project scope

HORIZON is an aggregate hospital resource intelligence and planning service. It manages hospital records, resource inventory, reserved quantities, minimum safety reserves, and additional demand. It generates deterministic, non-binding inter-hospital transfer recommendations. It does not store patient records, recommend treatment, dispatch resources, or change stock balances when a plan is generated.

## Definition of done

- [ ] Preserve the original default-branch commit using the requested backup-before-agent tag.
- [x] Provide a documented, runnable application with persistent storage.
- [x] Implement hospital, inventory, and demand management.
- [x] Generate deterministic recommendations without consuming reserved or safety-reserve stock.
- [x] Keep optimization read-only and label plans as dry runs.
- [x] Validate external input and return consistent JSON errors.
- [x] Protect non-loopback API listeners with bearer-token authentication.
- [x] Add unit and HTTP integration tests for domain rules, storage, planning, and security.
- [x] Keep the C++17/CMake entry point buildable and tested.
- [x] Add CI for supported Python versions and the C++ build.
- [x] Add container deployment configuration and a safe environment template.
- [x] Document setup, usage, API, configuration, architecture, security, deployment, and troubleshooting.
- [x] Persist dry-run planning snapshots and expose bounded planning-run history.
- [x] Record key aggregate operational changes in an application-level audit-event ledger.
- [x] Provide a responsive browser dashboard using same-origin, dependency-free static assets.
- [x] Provide a verified SQLite online-backup command with no-overwrite-by-default behavior.
- [x] Include dashboard assets in the container image and check JavaScript syntax in CI.
- [x] Expose Prometheus-compatible request counters, response-time histograms, and aggregate resource metrics with bounded labels.
- [ ] Verify a fresh Git clone using documented setup commands.
- [x] Record remaining blockers and limitations in PROGRESS.md.

## Prioritized milestones

1. **Foundation:** inspect the repository, verify access, record the baseline, and establish scope.
2. **Core service:** implement validated domain data, SQLite persistence, hospital/inventory/demand endpoints, and a read-only allocation planner.
3. **Reliability and security:** enforce input limits, reject malformed JSON and duplicate keys, secure non-loopback access, and add automated tests.
4. **Build and operations:** retain a tested C++17 demo, add CI and container deployment, provide a verified on-demand SQLite backup command, and document operations.
5. **Final verification:** run the complete test suites, inspect the published branch, and record any unavailable capabilities.

## Engineering decisions

- Use Python's standard library to avoid third-party runtime dependencies.
- Use SQLite for a single application instance and modest datasets; multi-instance deployments require a managed transactional database.
- Priority is an integer from 1 (lowest) through 5 (highest). Ties are deterministic.
- Transferable quantity is quantity minus reserved stock minus minimum reserve.
- A demand is additional demand at its receiving hospital; the receiver is never considered a donor for that demand.
- Resource units must match exactly.
- Optimization is a dry run. It does not reserve stock, execute transfers, or close demands.
- Bind to 127.0.0.1 by default. Non-loopback listeners require a bearer token; exposed deployments also require TLS termination and network controls.

## Verification status

The original commit SHA is preserved in PROGRESS.md. The connected GitHub integration does not expose tag creation, so the backup tag could not be pushed. Final verification run 51231564017 passed all six jobs: Python 3.11-3.14 (30 tests each), C++17 build/CTest, and dashboard JavaScript syntax/asset checks. A fresh clone could not be executed because DNS resolution for github.com was unavailable in the execution environment; GitHub Actions checked out and tested the repository successfully. Docker image execution and live deployment remain unverified because Docker and deployment credentials/target access were unavailable.
