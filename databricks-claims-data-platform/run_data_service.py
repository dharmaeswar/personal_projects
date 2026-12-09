"""Serve the FastAPI data-access service (uvicorn).

Usage: python run_data_service.py [port]   (default 8000)
Then:  curl http://127.0.0.1:8000/health
        curl "http://127.0.0.1:8000/claims?plan=Medicaid&limit=5"
Requires the pipeline to have run first (python run_pipeline.py) so the
lakehouse CSV mirrors exist.
"""
import sys

import uvicorn

from claims_platform.data_service import create_app

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    uvicorn.run(create_app(), host="127.0.0.1", port=port)
