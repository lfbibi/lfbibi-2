#!/usr/bin/env python3
"""Generate sing-box + Caddy config from env, then run both.

Converts a Route64 WireGuard IPv6 tunnel into a VLESS-over-WebSocket
node that edgetunnel can carry in its custom-preferred list:

    vless://<uuid>@<host>:443?...&type=ws&path=/ws-r64jp#<name>

Traffic policy:
  - IPv6 destinations  -> WireGuard tunnel (Route64 exit, e.g. Tokyo)
  - IPv4 destinations  -> direct from this host (the tunnel is IPv6-only;
                          without this fallback IPv4-only sites would fail)
  - DNS prefers IPv6, resolved over the tunnel, so dual-stack sites
    exit via Route64.

Secrets come only from environment variables. Nothing secret is baked
into the image or the repository.
"""
import json
import os
import signal
import subprocess
import sys

REQUIRED = [
    "WG_PRIVATE_KEY",       # WireGuard client private key (secret)
    "WG_ADDRESS",           # tunnel address, e.g. 2a11:6c7:xxxx:xxxx::2/64
    "WG_PEER_PUBLIC_KEY",   # Route64 server public key
    "WG_ENDPOINT_HOST",     # Route64 PoP endpoint IPv4/hostname
    "WG_ENDPOINT_PORT",     # Route64 PoP endpoint UDP port
    "NODE_UUID",            # VLESS uuid for this node (secret)
]

def load_dotenv():
    """Load KEY=VALUE pairs from a mounted config file (default /app/.env).

    Lets platforms that support file mounts (e.g. Hostly Files) supply
    secrets as an uploaded file instead of typed environment variables.
    Real environment variables win over file values.
    """
    path = os.environ.get("CONFIG_FILE", "/app/.env")
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def env(name, default=None):
    v = os.environ.get(name, default)
    return v.strip() if isinstance(v, str) else v

def udp_test_server(port):
    """UDP_TEST=1: probe outbound UDP (DNS query) before deploying secrets.

    Some free platforms block outbound UDP, which would break the
    WireGuard client. Deploy with only UDP_TEST=1, open /udp-test, and
    check the result before filling in any tunnel secrets.
    """
    import socket
    import struct
    from http.server import BaseHTTPRequestHandler, HTTPServer

    def probe():
        # Minimal DNS A query for example.com to 8.8.8.8:53 over UDP.
        tid = 0x1234
        q = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
        for label in b"example.com".split(b"."):
            q += bytes([len(label)]) + label
        q += b"\x00" + struct.pack(">HH", 1, 1)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(5)
        try:
            sock.sendto(q, ("8.8.8.8", 53))
            data, addr = sock.recvfrom(512)
            ok = len(data) >= 2 and struct.unpack(">H", data[:2])[0] == tid
            return {"udp_outbound": bool(ok), "reply_from": addr[0],
                    "bytes": len(data)}
        except Exception as e:
            return {"udp_outbound": False, "error": type(e).__name__}
        finally:
            sock.close()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/udp-test"):
                body = json.dumps(probe()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            else:
                body = b"hello"
                self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *a):
            pass

    print(f"route64-node: UDP test mode on port {port}", flush=True)
    HTTPServer(("0.0.0.0", port), H).serve_forever()


def main():
    load_dotenv()
    if env("UDP_TEST") == "1":
        udp_test_server(int(env("PORT", "8080")))
        return 0
    missing = [k for k in REQUIRED if not env(k)]
    if missing:
        print(f"missing required env: {', '.join(missing)}", file=sys.stderr)
        return 2

    port = int(env("PORT", "8080"))
    ws_path = env("WS_PATH", "/ws-r64jp")
    if not ws_path.startswith("/"):
        ws_path = "/" + ws_path
    inner_port = int(env("INNER_PORT", "10000"))
    mtu = int(env("WG_MTU", "1420"))
    ipv4_fallback = env("IPV4_FALLBACK", "direct").lower()  # direct | block

    route_rules = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"action": "resolve", "strategy": "prefer_ipv6"},
        {"ip_version": 6, "outbound": "wg-out"},
    ]
    if ipv4_fallback == "block":
        route_rules.append({"ip_version": 4, "action": "reject"})
    else:
        route_rules.append({"ip_version": 4, "outbound": "direct"})

    config = {
        "log": {"level": env("LOG_LEVEL", "warn"), "timestamp": True},
        "dns": {
            "servers": [
                {
                    "type": "udp",
                    "tag": "dns-remote",
                    "server": env("DNS_SERVER", "2606:4700:4700::1111"),
                    "detour": "wg-out",
                }
            ],
            "strategy": "prefer_ipv6",
            "final": "dns-remote",
        },
        "inbounds": [
            {
                "type": "vless",
                "tag": "vless-in",
                "listen": "127.0.0.1",
                "listen_port": inner_port,
                "users": [{"uuid": env("NODE_UUID")}],
                "transport": {"type": "ws", "path": ws_path},
            }
        ],
        "endpoints": [
            {
                "type": "wireguard",
                "tag": "wg-out",
                "mtu": mtu,
                "address": [env("WG_ADDRESS")],
                "private_key": env("WG_PRIVATE_KEY"),
                "peers": [
                    {
                        "address": env("WG_ENDPOINT_HOST"),
                        "port": int(env("WG_ENDPOINT_PORT")),
                        "public_key": env("WG_PEER_PUBLIC_KEY"),
                        "allowed_ips": ["::/0"],
                        "persistent_keepalive_interval": 15,
                    }
                ],
            }
        ],
        "outbounds": [{"type": "direct", "tag": "direct"}],
        "route": {
            "rules": route_rules,
            "final": "wg-out",
            "auto_detect_interface": True,
            "default_domain_resolver": "dns-remote",
        },
    }

    with open("/tmp/config.json", "w") as f:
        json.dump(config, f, indent=2)

    # Optional combined mode: when CONFIG_URL is set, also run the
    # relay-entry app (existing residential lines) in this container and
    # route its /ws-* paths to it. Lets one free-tier service carry both
    # the Route64 node and the relay lines without touching their paths.
    relay_port = int(env("RELAY_PORT", "3000"))
    combined = bool(env("CONFIG_URL"))
    if combined:
        caddyfile = f""":{port} {{
    handle {ws_path} {{
        reverse_proxy 127.0.0.1:{inner_port}
    }}
    handle {{
        reverse_proxy 127.0.0.1:{relay_port}
    }}
}}
"""
    else:
        caddyfile = f""":{port} {{
    handle {ws_path} {{
        reverse_proxy 127.0.0.1:{inner_port}
    }}
    handle {{
        respond "hello" 200
    }}
}}
"""
    with open("/tmp/Caddyfile", "w") as f:
        f.write(caddyfile)

    check = subprocess.run(
        ["sing-box", "check", "-c", "/tmp/config.json"],
        capture_output=True, text=True,
    )
    if check.returncode != 0:
        print("sing-box config check failed:", check.stderr, file=sys.stderr)
        return 1

    print(f"route64-node: ws path {ws_path}, port {port}, "
          f"ipv4 fallback {ipv4_fallback}", flush=True)

    procs = [
        subprocess.Popen(["sing-box", "run", "-c", "/tmp/config.json"]),
        subprocess.Popen(["caddy", "run", "--config", "/tmp/Caddyfile",
                          "--adapter", "caddyfile"]),
    ]
    if combined:
        relay_env = dict(os.environ, PORT=str(relay_port))
        procs.append(subprocess.Popen(
            ["node", "/app/relay-entry/index.js"], env=relay_env))
        print(f"route64-node: combined relay-entry on {relay_port}",
              flush=True)

    def stop(signum, _frame):
        for p in procs:
            p.terminate()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    rc = 0
    while True:
        for p in procs:
            code = p.poll()
            if code is not None:
                rc = code
                for q in procs:
                    if q.poll() is None:
                        q.terminate()
                return rc
        try:
            procs[0].wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass

if __name__ == "__main__":
    sys.exit(main())
