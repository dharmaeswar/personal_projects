"""Run the Trust Infra secrets operator API locally.

Usage: python run_service.py [--port 8080] [--db trust-infra.db]
"""
import argparse

from trust_infra import crypto
from trust_infra.server import TrustInfraService, run
from trust_infra.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default=":memory:")
    args = parser.parse_args()
    service = TrustInfraService(store=Store(args.db),
                                master_key=crypto.load_master_key())
    server, _ = run(port=args.port, service=service)
    print("Trust Infra secrets operator listening on 127.0.0.1:%d" % args.port)
    print("GET /health, GET /metrics, POST /v1/secrets, POST /v1/reconcile")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
