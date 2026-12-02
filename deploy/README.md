# Deployment

No live cluster was used; manifests are YAML-validated locally and the
Dockerfiles reuse the same build and test commands the project already
runs locally.

## Build the images

```bash
docker build -f deploy/docker/Dockerfile.backend -t care-ops-backend:latest .
docker build -f deploy/docker/Dockerfile.frontend -t care-ops-frontend:latest .
```

## Run on Kubernetes

```bash
kubectl apply -f deploy/k8s/
kubectl get pods -l app=care-ops-backend
kubectl get svc care-ops-frontend   # LoadBalancer address serves the React app
```

- Backend: 2 replicas, `/health` liveness and readiness probes, CPU/memory
  requests and limits. The Service exposes port 8000 inside the cluster;
  nginx in the frontend image proxies `/v1/` and `/health` to it.
- Frontend: 2 replicas serving the Vite production bundle from nginx.

## CI (pipeline definition, not yet wired to a runner)

On every push: `python -m pytest -q` for the backend, `npm test` in
`frontend/` for the React app, then `docker build` for both images. The
pipeline builds and tests both sides before any image is published.

## Cloud notes

- Analytics queries in `care_ops/analytics.py` mirror BigQuery
  aggregations (risk bands, daily throughput, overdue counts). In a GCP
  deployment they run as scheduled BigQuery queries writing to
  `care_ops_daily_throughput`-style tables; locally SQLite stands in.
- The same backend image runs on AWS (ECS/EKS) unchanged — it only needs
  Python 3.12 and a writable directory for its SQLite file.
