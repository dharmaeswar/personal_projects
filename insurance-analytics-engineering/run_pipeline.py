#!/usr/bin/env python3
"""Run the insurance analytics engineering pipeline end to end.

Usage (from this project folder):
    python run_pipeline.py
    python -m pytest -q
"""
from src.run import main

if __name__ == "__main__":
    main()
