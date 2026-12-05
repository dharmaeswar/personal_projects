"""Demo: score one sample loan with both model versions and print metrics."""

from prepayment_serving.api import PrepaymentServingApi

LOAN = {
    "loan_id": "LN-1", "wac": 7.5, "current_rate": 6.0,
    "loan_age_months": 36, "remaining_term_months": 324,
    "ltv": 0.80, "fico": 720, "balance": 400000.0,
}

if __name__ == "__main__":
    api = PrepaymentServingApi()
    for version in (None, "v1"):
        status, payload = api.serve(dict(LOAN, **(
            {"model_version": version} if version else {})))
        print(status, payload)
    print("metrics:", api.metrics_summary())
