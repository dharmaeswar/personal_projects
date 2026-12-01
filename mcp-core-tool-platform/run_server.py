"""Serve the demo MCP server over stdio (newline-delimited JSON-RPC)."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp_core.cli import build_server
from mcp_core.transport import StdioTransport

if __name__ == "__main__":
    StdioTransport(build_server()).serve_forever()
