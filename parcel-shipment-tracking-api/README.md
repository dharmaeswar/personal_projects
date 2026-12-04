# Parcel Shipment Tracking API

A C# ASP.NET Core 8 REST API for parcel shipment tracking, built as the role
project for the UPS — Sr Software Development Engineer application
(Flex Location: San Diego / Mahwah / Timonium / Atlanta / Bellevue). It
implements the core of a parcel carrier's tracking service: create shipments,
record scan events through a enforced lifecycle, and query shipment status —
plus an MCP-style tool surface so an AI agent can look a shipment up.

All data is synthetic demo data. There is no UPS affiliation, no real parcel
data, and no production system behind this service.

## What it does

- `GET /health` — liveness check (`{"status":"healthy",...}`).
- `POST /api/shipments` — create a shipment. Body: `origin`,
  `destination`, `serviceLevel` (`GROUND`, `AIR_2DAY`, `NEXT_DAY`),
  `weightKg` (0–70). Returns 201 with a generated `1Z...` tracking number.
  Same origin and destination, an unknown service level, or an out-of-range
  weight returns 400.
- `GET /api/shipments/{trackingNumber}` — one shipment, or 404.
- `GET /api/shipments?status=&destination=&page=&pageSize=` — list
  shipments, filtered by status or destination, paginated (page starts at 1,
  max 100 per page).
- `POST /api/shipments/{trackingNumber}/events` — append a scan event.
  Body: `status`, `location`, optional `note`, optional `idempotencyKey`.
  Returns 201 with the scan; an invalid transition returns 409, an unknown
  shipment 404, a missing location 400. A retried scan with the same
  `idempotencyKey` replays the original scan (200, no double move).
- `GET /api/shipments/{trackingNumber}/events` — full scan history in time
  order, or 404.
- `GET /mcp/tools/list` — lists the `get_shipment_status` tool.
- `POST /mcp/tools/call` — JSON-RPC-style tool call: `{ "tool":
  "get_shipment_status", "arguments": { "trackingNumber": "1Z..." } }`
  returns the shipment status and latest scan. Unknown tool → 400, unknown
  shipment → 404, missing tracking number → 400.

Shipment lifecycle (enforced server-side, single source of truth in
`Domain/Shipment.cs`): `Created → PickedUp → InTransit → OutForDelivery →
Delivered`, with `Exception` reachable from any in-flight state and able to
return to `InTransit`, and `Returned` from `InTransit`/`OutForDelivery`.
`Delivered` and `Returned` are terminal. Every status change publishes a
`ShipmentStatusChanged` domain event.

The store is SQLite (`Infrastructure/SqliteShipmentRepository.cs`): a
`Shipments` table and a `ScanEvents` table with a foreign key to it, an
idempotency unique constraint on `(TrackingNumber, IdempotencyKey)`, and
indexes on status, destination, and tracking number. Every statement is
parameterized SQL. SQLite stands in for the SQL Server database the team
runs in production — a `ShipmentsSqlServer` connection string is already in
`appsettings.json`, and the repository keeps the same shape against either
engine. Status values serialize as strings in JSON
(`JsonStringEnumConverter`), so clients see `"PickedUp"`, not `1`.

## Layout

```
ParcelTracking.sln
src/ParcelTracking.Api/
  Program.cs                    # wiring: controllers, Swagger, SQLite (in-memory, shared)
  Domain/Shipment.cs            # Shipment/ScanEvent records, status enum, transition table
  Application/ShipmentService.cs# validation, tracking-number generation, idempotency
  Application/Events.cs         # request DTOs, ShipmentStatusChanged event, publisher
  Infrastructure/SqliteShipmentRepository.cs  # parameterized ADO.NET repository
  Controllers/ShipmentsController.cs          # REST endpoints
  Controllers/McpController.cs               # MCP-style tool surface
tests/ParcelTracking.Api.Tests/
  ApiTests.cs                   # 30 xUnit tests over WebApplicationFactory (in-process)
```

## Run it

Requires the .NET 8 SDK.

```bash
dotnet run --project src/ParcelTracking.Api
# API on http://localhost:5190, Swagger UI at /swagger (Development)
```

Try it:

```bash
curl http://localhost:5190/health
curl -X POST http://localhost:5190/api/shipments \
  -H 'Content-Type: application/json' \
  -d '{"origin":"Buffalo, NY","destination":"Atlanta, GA","serviceLevel":"GROUND","weightKg":2.5}'
# -> {"trackingNumber":"1Z...","status":"Created",...}
curl -X POST http://localhost:5190/api/shipments/1Z.../events \
  -H 'Content-Type: application/json' \
  -d '{"status":"PickedUp","location":"Buffalo, NY","idempotencyKey":"scan-1"}'
curl http://localhost:5190/api/shipments/1Z...
```

Or with Docker (see `Dockerfile`):

```bash
docker build -t parcel-shipment-tracking-api .
docker run -p 8080:8080 parcel-shipment-tracking-api
# API on http://localhost:8080
```

Kubernetes: `k8s/deployment.yaml` deploys 2 replicas behind a ClusterIP
Service, with liveness and readiness probes on `/health`.

## Tests

```bash
./run_tests.sh
# or: dotnet test --framework net8.0
```

30 xUnit tests, all passing: create/validation rules for every service
level and weight bound, the full scan lifecycle to Delivered, invalid and
terminal transitions (409), idempotent replay and separate keys, list
filtering and pagination, and the MCP tool surface (list/call/unknown
tool/unknown shipment/missing tracking number). Tests run in-process via
`WebApplicationFactory<Program>` against the same in-memory SQLite store.

Note: the test project pins `xunit`/`xunit.runner.visualstudio` to 2.5.3
and references `Microsoft.Bcl.AsyncInterfaces` 8.0.0 explicitly — the
2.9.2 runner is not resolvable from the configured feed and the 3.0.0
runner breaks the v2 testhost. It also sets `System.Net.DisableIPv6` in
its runtimeconfig: in sandboxed environments whose egress proxy rewrites
IPv6 loopback connections, the vstest testhost cannot otherwise reach the
console over 127.0.0.1. `run_tests.sh` additionally unsets the proxy
environment variables before invoking `dotnet test` — with the proxy set,
the testhost connection fails and no tests run.
