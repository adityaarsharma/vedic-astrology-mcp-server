# SPDX-License-Identifier: AGPL-3.0-only
"""Starts the calculation server over HTTP. usage: python serve.py [port]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jyotisha_mcp_server import mcp

mcp.settings.host = "127.0.0.1"
mcp.settings.port = int(sys.argv[1]) if len(sys.argv) > 1 else 3033
mcp.settings.streamable_http_path = "/mcp"
mcp.run(transport="streamable-http")
