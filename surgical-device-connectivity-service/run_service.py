"""Run the device-connectivity REST service.

Usage: python3 run_service.py [--port 8080] [--secret <secret>]
"""
import argparse

from connectivity.service import ConnectivityService


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--secret", default="dev-only-secret-change-me")
    args = parser.parse_args()
    service = ConnectivityService(secret=args.secret, port=args.port)
    service.register_client(
        "field-gateway", "gateway-secret",
        ["devices:read", "devices:write", "telemetry:write",
         "logs:write", "commands:read", "commands:write"])
    service.start()
    print("device-connectivity service on http://127.0.0.1:%d"
          % service.actual_port)
    print("health: GET /health   token: POST /v1/token")
    try:
        import time
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        service.stop()


if __name__ == "__main__":
    main()
