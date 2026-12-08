#!/usr/bin/env python3
"""Run the R&D rating-factor research and write the research note.

Usage (from this project folder):
    python run_rating_research.py
    python -m pytest -q tests/test_rating_research.py
"""
from src.rating_research import main

if __name__ == "__main__":
    main()
