# Trading Data Workbench backend — container deployment (AbbVie R00154755 update).
# Standard-library-only Python service; no third-party runtime deps to install.
FROM python:3.12-slim
WORKDIR /app
COPY backend/trading_workbench ./backend/trading_workbench
COPY run_service.py schema.sql ./
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["python", "run_service.py"]
