"""Run the freight planning optimizer API on 127.0.0.1:8080.

Run: python run_service.py
"""
from freight_optimizer.api import serve

if __name__ == "__main__":
    print("Freight planning optimizer API on http://127.0.0.1:8080")
    serve()
