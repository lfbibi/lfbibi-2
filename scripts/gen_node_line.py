#!/usr/bin/env python3
"""Print the edgetunnel custom-preferred node line for this deployment.

Usage:
  NODE_HOST=<public host> NODE_UUID=<uuid> [WS_PATH=/ws-r64jp] \
  [NODE_NAME=TG灵风-日本-Route64东京] python3 scripts/gen_node_line.py

The output contains the node UUID: treat it as a credential.
Paste it into the edgetunnel admin custom-preferred box; do not commit it.
"""
import os
import sys
import urllib.parse

host = os.environ.get("NODE_HOST", "").strip()
uuid = os.environ.get("NODE_UUID", "").strip()
path = os.environ.get("WS_PATH", "/ws-r64jp").strip()
name = os.environ.get("NODE_NAME", "TG灵风-日本-Route64东京").strip()

if not host or not uuid:
    print("NODE_HOST and NODE_UUID are required", file=sys.stderr)
    sys.exit(2)

q = urllib.parse.urlencode({
    "encryption": "none",
    "security": "tls",
    "sni": host,
    "type": "ws",
    "host": host,
    "path": path,
})
print(f"vless://{uuid}@{host}:443?{q}#{name}")
