# Deployment Guardrails Platform — container image.
# Multi-stage build: copy only the package, runner, health server and
# config into the final image. Runs as a non-root user, matching the
# platform's own guardrail that secrets and privileges stay out of
# the container. The image serves the /health and /ready endpoints
# the Kubernetes probes below rely on.
FROM python:3.12-slim AS base

WORKDIR /app
COPY deployment_guardrails ./deployment_guardrails
COPY run_platform.py services.json ./
COPY requirements.txt ./

RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 guardrails

USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"

CMD ["python", "-m", "deployment_guardrails.health_server", "--port", "8080"]
