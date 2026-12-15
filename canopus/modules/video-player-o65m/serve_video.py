#!/usr/bin/env python3
"""
Tiny HTTP/1.0 server for REDMI Watch 5 eSIM (o65m) video_player v0.2.0.
Serves assets/video_demo_15s.mp4 (or a custom .mp4 path) over bt-net / Wi-Fi.
"""
import http.server
import socket
import sys
import time
from pathlib import Path

PORT = 8766
VIDEO_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else (Path(__file__).parent / "assets" / "video_demo_15s.mp4")


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


class VideoHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n).decode("utf-8", errors="replace") if n > 0 else ""
        ts = time.strftime("%H:%M:%S")
        print(f"\n===== [WATCH LOG {ts}] =====\n{body.rstrip()}\n==============================", flush=True)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"OK")

    def do_GET(self):
        if not VIDEO_PATH.exists():
            self.send_error(404, f"Missing {VIDEO_PATH}")
            return
        data = VIDEO_PATH.read_bytes()
        t0 = time.time()
        print(f"[Watch Pull] {self.client_address[0]} -> {VIDEO_PATH.name} ({len(data)} bytes)")
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        chunk = 16384
        sent = 0
        try:
            for i in range(0, len(data), chunk):
                self.wfile.write(data[i:i + chunk])
                self.wfile.flush()
                sent += min(chunk, len(data) - i)
            dt = max(time.time() - t0, 0.01)
            print(f"[Done] Sent {sent / 1024:.1f} KB in {dt:.2f}s ({sent / 1024 / dt:.1f} KB/s)")
        except BrokenPipeError:
            print(f"[Abort] Client closed after {sent / 1024:.1f} KB")

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    if not VIDEO_PATH.exists():
        print(f"Error: video file not found: {VIDEO_PATH}", file=sys.stderr)
        sys.exit(1)
    ip = get_lan_ip()
    print(f"Serving {VIDEO_PATH} ({VIDEO_PATH.stat().st_size / 1024:.1f} KB)")
    print(f"URL: http://{ip}:{PORT}/video_demo_15s.mp4")
    print("Waiting for watch to tap「从 Mac 网络拉取视频」...")
    http.server.HTTPServer(("0.0.0.0", PORT), VideoHandler).serve_forever()
