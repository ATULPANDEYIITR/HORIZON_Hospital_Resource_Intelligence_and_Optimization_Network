# HORIZON implementation plan

## Project scope

HORIZON is an aggregate hospital resource intelligence and planning service. It manages hospital records, resource inventory, reserved quantities, minimum safety reserves, and additional demand. It generates deterministic, non-binding inter-hospital transfer recommendations. It does not store patient records, recommend treatment, dispatch resources, or change stock balances when a plan is generated.

## Definition of done

- [ ] Preserve the original default-branch commit as a recoverable backup reference.
- [ ] Provide a documented, runnable application with persistent storage.
- [ ] Implement hospital, inventory, and demand management.
- [ ] Generate deterministic recommendations without consuming reserved or safety-reserve stock.
- [ ] Keep optimization read-only and label plans as dry runs.
- [ ] Validate external input and return consistent JSON errors.
- [ ] Protect non-loopback API listeners with bearer-token authentication.
- [ ] Add unit and HTTP integration tests for domain rules, storage, planning, and security.
- [ ] Keep the C++17/CMake entry point buildable and tested.
- [ ] Add CI for supported Python versions and the C++ build.
- [ ] Add container deployment configuration and a safe environment template.
- [ ] Document setup, usage, API, configuration, architecture, security, deployment, and troubleshooting.
- [ ] Verify a clean copy using documented commands.
- [ ] Record remaining blockers and limitations in PROGRESS.md.

## Prioritized milestones

1. **Foundation:** inspect the repository, verify access, record the baseline, and establish scope.
2. **Core service:** implement validated domain data, SQLite persistence, hospital/inventory/demand endpoints, and a read-only allocation planner.
3. **Reliability and security:** enforce input limits, reject malformed JSON and duplicate keys, secure non-loopback access, and add automated tests.
4. **Build and operations:** retain a tested C++17 demo, add CI and container deployment, and document operations.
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
