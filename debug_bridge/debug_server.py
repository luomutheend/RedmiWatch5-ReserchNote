#!/usr/bin/env python3
"""
debug_server.py — Zero-dependency host console for o65m `debug_agent.wasm`.

Listens for outbound reverse-TCP connections from the watch (over Bluetooth
network sharing `bt-net`/`tun0` or LAN Wi-Fi `wlan0`) and provides an
interactive NSH / file-read / insmod / dlopen console.

Usage:
    python3 debug_bridge/debug_server.py --host 0.0.0.0 --port 9999
"""

import argparse
import socket
import sys

END_MARKER = b"---END---\n"


def recv_until_marker(conn: socket.socket) -> str:
    buf = bytearray()
    while True:
        chunk = conn.recv(4096)
        if not chunk:
            break
        buf.extend(chunk)
        if END_MARKER in buf:
            idx = buf.index(END_MARKER)
            return buf[:idx].decode("utf-8", errors="replace")
    return buf.decode("utf-8", errors="replace")


def main() -> int:
    p = argparse.ArgumentParser(description="Reverse-TCP debug console for REDMI Watch 5 eSIM (o65m)")
    p.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    p.add_argument("--port", type=int, default=9999, help="Listen port (default: 9999)")
    args = p.parse_args()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.host, args.port))
    srv.listen(1)
    print(f"[debug_server] Listening on {args.host}:{args.port} — waiting for o65m watch...")

    try:
        while True:
            conn, addr = srv.accept()
            print(f"[debug_server] Watch connected from {addr[0]}:{addr[1]}")
            try:
                banner = recv_until_marker(conn)
                if banner.strip():
                    print(banner.strip())
                while True:
                    try:
                        cmd = input("o65m> ").strip()
                    except (EOFError, KeyboardInterrupt):
                        print("\n[debug_server] Closing session.")
                        return 0
                    if not cmd:
                        continue
                    conn.sendall((cmd + "\n").encode("utf-8"))
                    if cmd == "quit":
                        print("[debug_server] Sent quit to watch agent.")
                        break
                    out = recv_until_marker(conn)
                    if out:
                        print(out, end="" if out.endswith("\n") else "\n")
            except (ConnectionResetError, BrokenPipeError):
                print("[debug_server] Watch disconnected; waiting for reconnect...")
            finally:
                conn.close()
    finally:
        srv.close()


if __name__ == "__main__":
    raise SystemExit(main())
