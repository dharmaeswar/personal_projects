#!/usr/bin/env python3
"""Start the member care-ops API on http://127.0.0.1:8000 (or a given port).

Usage: python run_service.py [port]
"""

import sys

sys.path.insert(0, ".")

from care_ops.app import main

if __name__ == "__main__":
    main()
