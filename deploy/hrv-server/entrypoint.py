#!/usr/bin/env python3
"""Unified Docker entrypoint running HRV export receiver (:8765) and dashboard (:8766)."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import os
import signal
import sys
import threading

SCRIPTS_DIR = "/app/scripts"
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hrv_dashboard  # noqa: E402
import hrv_export_server  # noqa: E402


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)

    exports_dir = os.environ.get("EXPORTS_DIR", "/data/exports")
    html_path = os.environ.get("HTML_PATH", "/app/dashboard/index.html")
    export_port = int(os.environ.get("EXPORT_PORT", "8765"))
    dashboard_port = int(os.environ.get("DASHBOARD_PORT", "8766"))

    os.makedirs(exports_dir, exist_ok=True)
    store = hrv_dashboard.ExportsStore(exports_dir)
    records, files = store.get_records()

    export_srv = ThreadingHTTPServer(("0.0.0.0", export_port), hrv_export_server.make_handler(exports_dir))
    dash_srv = ThreadingHTTPServer(("0.0.0.0", dashboard_port), hrv_dashboard.make_handler(store, html_path))

    stop_event = threading.Event()

    def _handle_sig(signum, _frame) -> None:
        print(f"收到信号 {signum}，正在关闭 HRV 服务...", flush=True)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    t_export = threading.Thread(target=export_srv.serve_forever, name="hrv-export", daemon=True)
    t_dash = threading.Thread(target=dash_srv.serve_forever, name="hrv-dashboard", daemon=True)
    t_export.start()
    t_dash.start()

    print(
        f"[hrv-server] 已启动 -> Export Receiver: 0.0.0.0:{export_port} | Dashboard: 0.0.0.0:{dashboard_port}",
        flush=True,
    )
    print(
        f"[hrv-server] 数据目录: {exports_dir} ({len(files)} 个导出文件, 合并共 {len(records)} 条唯一记录)",
        flush=True,
    )

    try:
        while not stop_event.wait(1.0):
            pass
    finally:
        export_srv.shutdown()
        dash_srv.shutdown()
        export_srv.server_close()
        dash_srv.server_close()
        print("[hrv-server] 已停止。", flush=True)


if __name__ == "__main__":
    main()
