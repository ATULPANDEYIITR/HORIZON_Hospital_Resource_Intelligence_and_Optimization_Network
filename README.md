# HORIZON

**Hospital Resource Intelligence and Optimization Network** is a lightweight, self-hosted service for tracking aggregate hospital resources and producing reserve-aware transfer recommendations. It includes a Python JSON API backed by SQLite and a separately buildable C++17 planning demonstration.

> HORIZON is an operational planning aid, not a clinical decision-support system. It does not store patient records, recommend treatment, dispatch resources, or execute transfers. A generated plan is a dry run and must be reviewed by an authorized human before any real-world action.

## Features

- Register hospitals using a unique code, name, and region.
- Track resource quantities, already-reserved stock, minimum safety reserves, and units.
- Record additional demand at a receiving hospital with a priority from 1 (lowest) to 5 (highest).
- Generate deterministic transfer recommendations across hospitals.
- Preserve both reserved quantities and minimum safety reserves.
- Never use a receiving hospital as a donor for its own demand.
- Keep incompatible units separate.
- Persist operational records, optimizer snapshots, and application-level audit events in SQLite without third-party Python packages.
- Create consistent SQLite backups while the service is running, with integrity checks and overwrite protection.
- Review prior planning runs and filter bounded audit-event history through read-only API endpoints.
- Export Prometheus-compatible HTTP request/latency metrics and aggregate hospital/resource gauges.
- Return JSON errors and apply request-size, field, type, and range validation.
- Require bearer-token authentication when the service binds to a non-loopback address.
- Include Python unit and HTTP integration tests, C++17 smoke tests, GitHub Actions CI, and container deployment files.

## Requirements

- Python 3.11 or newer for the API and test suite.
- CMake 3.20 or newer and a C++17 compiler for the optional native demo.
- Docker Engine with the Compose plugin for container deployment.

No Python package installation is required.

## Run locally

    git clone https://github.com/ATULPANDEYIITR/HORIZON_Hospital_Resource_Intelligence_and_Optimization_Network.git
    cd HORIZON_Hospital_Resource_Intelligence_and_Optimization_Network
    python main.py

The service listens on http://127.0.0.1:8000 by default and creates data/horizon.db on first use. The local default binds only to the loopback interface. Open http://127.0.0.1:8000/ for the browser dashboard. Stop the service with Ctrl+C.

Check service health:

    curl http://127.0.0.1:8000/healthz

Expected response:

    {"status":"ok","service":"horizon"}

## API workflow

All API payloads are JSON objects. Use Content-Type: application/json for write requests.

### 1. Register hospitals

    curl -X POST http://127.0.0.1:8000/api/v1/hospitals \
      -H "Content-Type: application/json" \
      -d '{"code":"NORTH-01","name":"North General Hospital","region":"North"}'

The response contains a generated id. Save it for subsequent inventory and demand requests. Register each hospital only once; code is unique.

### 2. Record inventory

    curl -X PUT http://127.0.0.1:8000/api/v1/hospitals/HOSPITAL_ID/inventory/icu_bed \
      -H "Content-Type: application/json" \
      -d '{"quantity":20,"reserved":3,"min_reserve":2,"unit":"beds"}'

The transferable quantity is quantity minus reserved minus min_reserve. In this example, 15 beds can be considered by the planner. Updating an existing hospital/resource pair replaces its inventory figures; it does not create a transfer transaction.

Resource type names must start with a lowercase letter and may contain lowercase letters, digits, and underscores. Use the same resource type and unit at all hospitals that may exchange that resource.

### 3. Record demand

    curl -X POST http://127.0.0.1:8000/api/v1/demands \
      -H "Content-Type: application/json" \
      -d '{"hospital_id":"RECEIVING_HOSPITAL_ID","resource_type":"icu_bed","quantity":8,"priority":5,"unit":"beds"}'

A demand represents additional quantity needed by the receiving hospital. Priority is optional and defaults to 3. Valid priorities are integers from 1 through 5.

### 4. Generate a plan

    curl -X POST http://127.0.0.1:8000/api/v1/optimize

The endpoint returns a plan with a generated timestamp, the deterministic planning method, per-resource summaries, transfer suggestions, and per-demand allocated/unfilled quantities. Resource summaries are grouped by resource type and unit, so beds, cylinders, and other unlike quantities are never added together. It is read-only: it does not change inventory, reserve stock, close demands, or mark transfers as complete. The same database state produces the same allocation ordering.

### Retry-safe creation

Clients may send an Idempotency-Key header on hospital and demand creation requests. Keys must contain 8-128 letters, digits, dots, underscores, colons, or hyphens. Retrying the same request with the same key returns the original record rather than creating a duplicate. Reusing a key for a different request returns HTTP 409. Keys are retained for 24 hours; after expiry, a repeated request may be treated as new. The feature is optional, and requests without the header retain their original behavior.

### Read endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /healthz | Liveness check; no authentication required |
| GET | /readyz | Database schema readiness check; no authentication required |
| GET | /metrics | Prometheus-compatible operational metrics; protected when bearer authentication is configured |
| GET | /api/v1/summary | Hospital, open-demand, planning-run and audit-event totals, plus resource totals |
| GET | /api/v1/hospitals | List hospitals |
| GET | /api/v1/hospitals/{hospital_id} | Read one hospital |
| GET | /api/v1/hospitals/{hospital_id}/inventory | Read one hospital's inventory |
| GET | /api/v1/inventory | Read inventory across all hospitals |
| GET | /api/v1/demands | Read open and closed demand records |
| GET | /api/v1/planning-runs?limit=20&offset=0 | List saved dry-run planning summaries |
| GET | /api/v1/planning-runs/{run_id} | Retrieve one saved planning snapshot |
| GET | /api/v1/audit-events?limit=20&offset=0 | Read operation history; optional event_type filter |

### Write endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /api/v1/hospitals | Register a hospital |
| PUT | /api/v1/hospitals/{hospital_id}/inventory/{resource_type} | Create or replace one inventory record |
| POST | /api/v1/demands | Record additional resource demand |
| PATCH | /api/v1/demands/{demand_id} | Close a demand using {"status":"closed"} |
| POST | /api/v1/optimize | Generate a read-only plan |

Planning-run and audit-event lists accept limit (1-100, default 20) and offset (0-1000000, default 0), and return a has_more flag. Unknown or repeated query parameters are rejected. Audit events may be filtered by event_type.

Errors use a JSON object such as {"error":"Hospital not found."}. Common status codes are 400 for invalid input, 401 for missing/invalid authentication, 404 for unknown resources or routes, 409 for uniqueness conflicts, and 500 for unexpected server errors.

## Prometheus metrics

HORIZON exposes `GET /metrics` in Prometheus text exposition format (0.0.4). Scrape this endpoint from a monitoring system to collect HTTP request counts, response-time histograms, and database-backed operational totals.

The endpoint exports:

- `horizon_http_requests_total`: completed responses grouped by a bounded HTTP method and numeric status code.
- `horizon_http_request_duration_seconds`: response-time histogram with fixed buckets from 5 ms through 10 seconds, plus the total count and sum.
- `horizon_hospitals_total`, `horizon_open_demands_total`, `horizon_planning_runs_total`, and `horizon_audit_events_total`: current aggregate database counts.
- `horizon_resource_quantity`, `horizon_resource_reserved_quantity`, `horizon_resource_min_reserve_quantity`, and `horizon_resource_available_quantity`: resource totals grouped by resource type and unit.

Request counters and latency observations are held in memory and reset when the process restarts. Database-backed gauges are refreshed from SQLite on each scrape. The exporter does not use request paths, hospital IDs/names, or patient-level values as metric labels. Resource type and unit are the only resource labels.

Example local scrape:

    curl http://127.0.0.1:8000/metrics

When `HORIZON_API_TOKEN` is configured, `/metrics` uses the same bearer-token protection as operational API routes. Include `Authorization: Bearer YOUR_TOKEN` in the scrape configuration. Keep the endpoint on a trusted monitoring network and do not expose plain HTTP directly to the public internet.

## Configuration

Settings are read from environment variables:

| Variable | Default | Description |
|---|---|---|
| HORIZON_HOST | 127.0.0.1 | IPv4 bind address. Non-loopback addresses require a bearer token. |
| HORIZON_PORT | 8000 | TCP port, from 1 through 65535. |
| HORIZON_DB_PATH | ./data/horizon.db | SQLite database location. |
| HORIZON_API_TOKEN | unset | Optional bearer token for local binding; mandatory for non-loopback binding. Must be at least 24 non-whitespace characters. |
| HORIZON_LOG_LEVEL | INFO | Python logging level. |

Copy .env.example to .env when using a tool that loads dotenv files. The application itself reads process environment variables and does not parse .env automatically. Never commit a real token or database file.

For example, to expose the API on a private network, set HORIZON_HOST=0.0.0.0 and provide a random HORIZON_API_TOKEN value of at least 24 characters. Send the token as Authorization: Bearer YOUR_TOKEN. The health endpoint is intentionally unauthenticated for service monitoring. Do not expose plain HTTP directly to the public internet; terminate TLS at a trusted reverse proxy and restrict network access.

## Database backup and restore

Create a consistent backup without stopping the running service. The command uses SQLite's online backup API, so committed data in the write-ahead log is included. It verifies the backup with SQLite integrity and foreign-key checks before publishing the destination file.

PowerShell example:

    New-Item -ItemType Directory -Force .\backups | Out-Null
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    python -m horizon.backup --source .\data\horizon.db --destination ".\backups\horizon-$stamp.db"

Linux/macOS example:

    mkdir -p backups
    python -m horizon.backup --source ./data/horizon.db --destination "./backups/horizon-$(date -u +%Y%m%dT%H%M%SZ).db"

The source defaults to HORIZON_DB_PATH when --source is omitted. The destination must be a new file by default. To replace an existing backup intentionally, add --overwrite. The command writes a JSON result with the destination, file size, timestamp, and verification status. A failed verification does not publish the backup.

Restore procedure:

1. Stop HORIZON cleanly.
2. Preserve the current database file before replacing it.
3. Remove stale SQLite -wal and -shm sidecar files only after the service has stopped.
4. Copy the selected verified backup to the configured HORIZON_DB_PATH.
5. Start HORIZON and check /readyz.

PowerShell example, when using the default database path:

    Copy-Item .\data\horizon.db .\data\horizon-before-restore.db
    Remove-Item .\data\horizon.db-wal, .\data\horizon.db-shm -ErrorAction SilentlyContinue
    Copy-Item .\backups\horizon-backup.db .\data\horizon.db -Force

Use a new timestamped destination for routine backups. Store copies outside the host running HORIZON and define a retention schedule for operational use. This command creates on-demand local backups; it does not schedule backups, upload off-site copies, or test a full disaster-recovery process.

## Architecture

    HTTP clients
        |
        v
    horizon.api  -- JSON routes, input limits, bearer authentication
        |
        +------ horizon.domain   -- normalization and validation
        |
        +------ horizon.store    -- SQLite persistence and transactions
        |
        +------ horizon.planner  -- deterministic reserve-aware dry-run planner
        +------ horizon.metrics  -- bounded Prometheus request and resource telemetry

- main.py: environment configuration and service lifecycle.
- horizon/api.py: standard-library HTTP server and JSON API.
- horizon/domain.py: strict payload validation and generated identifiers/timestamps.
- horizon/store.py: SQLite schema, indexes, parameterized operations, planning snapshots, and application-level audit history.
- horizon/planner.py: deterministic allocation recommendations.
- horizon/metrics.py: thread-safe Prometheus counters, latency histogram, and aggregate resource gauges.
- main.cpp and CMakeLists.txt: independent C++17 planner demonstration and CTest smoke target.
- tests/: domain, persistence, planner, security, and HTTP integration tests.

## Planning behavior and limitations

The planner uses a deterministic greedy heuristic. It processes higher-priority demands first, then earlier-created demands, and chooses donor hospitals with the largest remaining transferable quantity first. Ties are resolved by hospital code and ID. It subtracts both reserved stock and minimum safety reserves before allocating.

This first version does not model travel time, geography, cold-chain constraints, resource compatibility beyond resource type and unit, staffing qualifications, replenishment lead times, transfer costs, or simultaneous multi-resource bundles. It is not a global mathematical optimizer. Recommendations are not dispatched or written back into inventory. Validate local policy and operational constraints before acting on any recommendation.

SQLite is intended for a single service instance and modest datasets. The store serializes access through one connection. For high availability, multi-instance workloads, or large operational deployments, replace SQLite with a managed transactional database and add organizational identity, role-based permissions, audit retention, backups, and monitored TLS termination.

## Tests and native build

Run Python compile checks and the full unit/integration suite:

    python -m compileall -q horizon main.py tests
    python -m unittest discover -s tests -v

Build and test the C++17 demonstration:

    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
    cmake --build build --parallel
    ctest --test-dir build --output-on-failure

GitHub Actions runs the Python suite on Python 3.11, 3.12, 3.13, and 3.14 on Linux, repeats the full suite on Windows with Python 3.13, checks browser dashboard JavaScript syntax and asset presence, and builds/tests the C++17 demonstration on pushes and pull requests targeting main. The workflow uses the current Node 24-compatible major releases of the official checkout and Python setup actions.

## Container deployment

The provided Compose configuration publishes the service only on host loopback, runs it as a non-root user, makes the container root filesystem read-only, drops Linux capabilities, stores SQLite data in a named volume, and uses the database readiness endpoint for its container health check.

    cp .env.example .env

Set HORIZON_API_TOKEN in .env to a randomly generated value of at least 24 characters, then run:

    docker compose up --build -d
    docker compose ps
    docker compose logs -f horizon

The browser dashboard is available at http://127.0.0.1:8000/ and the JSON API is available under /api/v1/. The dashboard page and static assets are public so users can enter the bearer token; operational API routes still require the token on non-loopback listeners. Health and readiness checks use /healthz and /readyz and do not require authentication.

Stop the container without deleting its persistent data volume:

    docker compose down

Do not run docker compose down -v unless you intentionally want to delete the persisted application data.

## Troubleshooting

- Port already in use: set HORIZON_PORT to an unused port and update the client URL.
- Non-loopback startup rejected: set a strong HORIZON_API_TOKEN before changing HORIZON_HOST from 127.0.0.1.
- 401 response: include the exact Authorization: Bearer ... header.
- 400 response: confirm JSON content type, required fields, integer values, allowed priorities, and the quantity/reserve relationship.
- 404 response: verify the hospital or demand ID and endpoint path.
- 409 response: hospital codes must be unique.
- Database locked or unavailable: ensure only the intended service instance uses the SQLite file and that the process can write to its parent directory.
- Compose refuses to start: set HORIZON_API_TOKEN in .env before running docker compose up.
- Health check fails: inspect docker compose logs horizon, confirm port 8000 is available, and check container health status. The readiness probe also requires the SQLite schema to be accessible.

## Security and data handling

HORIZON stores aggregate operational resource information only. The API has no patient, diagnosis, treatment, or clinical-note fields. Do not place patient-identifiable information in hospital names, resource names, or other fields. Loopback binding is the default; network listeners require bearer authentication. The audit-event endpoint is an application-level append-only record of hospital creation, inventory updates, demand creation/closure, and planning-run generation. Events include operation metadata and aggregate quantities, not patient records. The service does not provide cryptographic tamper evidence, actor identity, role-based permissions, retention policy, or automatic backups; do not treat this ledger as a regulatory compliance system. The API also does not provide TLS or organizational identity. Add those controls in the deployment environment before using the service for sensitive operational workflows.
