# Deploy notes — AWS (ECS + RDS Postgres + S3 + API Gateway)

How this service maps onto the stack the IQVIA posting names. This is
a design note for the portfolio, not a live deployment: nothing here
has been deployed to AWS, and no AWS account is used by this repo.

## Target architecture

- **React dashboard** (`frontend/`) — built with Vite, shipped as
  static files behind CloudFront + S3. The dev proxy in
  `vite.config.js` forwards `/events`, `/clusters`, `/quarantine`,
  `/segments`, `/identities`, `/health`, and `/metrics` to the API on
  `:8080`; in production those paths go through API Gateway to the
  service instead.
- **Python API** (`identity_service/api.py`) — containerised (see
  `Dockerfile`) and run on **ECS Fargate** behind an Application Load
  Balancer. One task per Availability Zone; health checks hit
  `GET /health`. The service is stateless apart from its store, so it
  scales by adding tasks.
- **PostgreSQL on RDS** — the schema in
  `identity_service/storage.py` (`POSTGRES_DDL`) is the deploy target:
  `identity_events`, `identity_clusters`, `identity_links`, and
  `audience_exports`. Local runs use `SqliteIdentityStore`, the same
  tables and queries against SQLite; the Postgres DDL is the source of
  truth and the SQLite differences (JSON text for JSONB, ISO text for
  TIMESTAMPTZ) are documented in the module docstring. Connection
  pooling at the service (one pool per task, sized to the RDS
  `max_connections` budget) keeps a lookup at one indexed query on
  `identity_links` instead of a graph walk.
- **Audience export to S3** — the export job writes the CSV +
  reconciliation manifest to `s3://audience-exports/<segment>/` (see
  `record_export` in `storage.py`), and a **Lambda** triggered by the
  S3 put notifies the downstream CRM team. Raw device IDs and cookies
  never leave the platform in the file; the export is keyed on the
  hashed email or the stable cluster ID.
- **API Gateway** — fronts the service for external callers with
  per-key throttling; internal callers (the dashboard, the export
  Lambda) go through the load balancer directly.

## Terraform skeleton

`terraform/main.tf` declares the RDS Postgres instance, the S3 export
bucket, and the ECS cluster/service. It is a skeleton: values are
variables, no state backend is configured, and `terraform plan` has
not been run against a real account. It shows the shape of the
infrastructure, not a provisioned environment.

## Security notes (OWASP)

- All API input is validated before it is trusted: event ingest
  schema-checks every row and quarantines bad rows with a reason
  instead of dropping them; segment rules fail at definition time on
  unknown fields or operators.
- Identifiers in URLs are URL-decoded once and validated by
  `make_identifier`; unknown identifier types return 400.
- The service binds `127.0.0.1` by default; in ECS it sits behind the
  load balancer in a private subnet, with no public IP on the tasks.
- No secrets in this repo: the database URL is read from the
  environment at deploy time, and the local demo needs none.
