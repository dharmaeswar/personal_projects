"""Run the enterprise forecasting demo: python run_enterprise_forecasting.py"""
import json

from inventory_ds.enterprise_forecasting import run_demo

if __name__ == "__main__":
    print(json.dumps(run_demo(), indent=2))
