#!/usr/bin/env python3
"""Local HTTP receiver for exporting HRV summary + raw PPG/RR data from REDMI Watch 5 eSIM."""

import argparse
import csv
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import threading

DEFAULT_PORT = 8765
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT_DIR = os.environ.get("EXPORTS_DIR") or os.path.join(_REPO_ROOT, "exports")


def detect_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def decode_raw_session(raw: dict) -> tuple[list[int], list[int]]:
    """Reconstruct lossless PPG values and timestamps (ms) from delta-encoded raw session."""
    if not raw or not raw.get("sampleCount"):
        return [], []
    ppg = [int(raw["ppg0"])]
    ts = [int(raw["startTs"])]
    dppg = raw.get("dppg") or []
    dt = raw.get("dt") or []
    n = min(len(dppg), len(dt))
    for i in range(n):
        ppg.append(ppg[-1] + int(dppg[i]))
        ts.append(ts[-1] + int(dt[i]))
    return ppg, ts


def fmt_local_dt(ts_ms: int) -> str:
    if not ts_ms:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d %H:%M:%S")


def fmt_file_stamp(ts_ms: int) -> str:
    if not ts_ms:
        return "unknown"
    return datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y%m%d_%H%M%S")


def write_export_bundle(batch: dict, out_dir: str) -> dict:
    """Persist received export batch to summary CSV, full raw JSON, and Kubios RR text files."""
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    history = batch.get("history") or []
    raw_by_ts = batch.get("rawSessions") or {}

    csv_path = os.path.join(out_dir, f"hrv_summary_{stamp}.csv")
    json_path = os.path.join(out_dir, f"hrv_raw_{stamp}.json")
    kubios_dir = os.path.join(out_dir, f"rr_kubios_{stamp}")

    enriched_sessions = []
    kubios_files = []

    # 1. Summary CSV (UTF-8 BOM so macOS Excel opens directly without garbled text)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "timestamp_ms",
            "datetime_local",
            "mode",
            "sleep_state",
            "rmssd_ms",
            "sdnn_ms",
            "pnn50_pct",
            "bpm",
            "valid_beats",
            "hz",
            "rr_count",
            "ppg_samples",
            "has_raw",
        ])
        for rec in history:
            ts = int(rec.get("ts") or 0)
            mode = rec.get("mode") or ""
            sleep_raw = rec.get("sleep")
            sleep_state = "sleep" if sleep_raw == 1 else ("awake" if sleep_raw == 0 else "")
            raw_entry = raw_by_ts.get(ts)
            raw_obj = raw_entry.get("raw") if raw_entry else None
            ppg, ts_arr = decode_raw_session(raw_obj) if raw_obj else ([], [])
            rr = list((raw_obj or {}).get("rr") or [])
            rr_contig = list((raw_obj or {}).get("rrContig") or [])
            has_raw = bool(raw_obj)
            rr_count = len(rr) if rr else int(rec.get("rrCount") or 0)
            ppg_count = len(ppg) if ppg else int(rec.get("sampleCount") or 0)

            writer.writerow([
                ts,
                fmt_local_dt(ts),
                mode,
                sleep_state,
                rec.get("rmssd"),
                rec.get("sdnn"),
                rec.get("pnn50"),
                rec.get("bpm"),
                rec.get("beats"),
                rec.get("hz"),
                rr_count,
                ppg_count,
                1 if has_raw else 0,
            ])

            session_item = {
                "ts": ts,
                "datetimeLocal": fmt_local_dt(ts),
                "mode": mode,
                "sleepState": sleep_state,
                "metrics": {
                    "rmssd": rec.get("rmssd"),
                    "sdnn": rec.get("sdnn"),
                    "pnn50": rec.get("pnn50"),
                    "bpm": rec.get("bpm"),
                    "beats": rec.get("beats"),
                    "hz": rec.get("hz"),
                },
                "hasRaw": has_raw,
            }
            if raw_obj:
                session_item["polarity"] = raw_obj.get("polarity")
                session_item["rrMs"] = rr
                session_item["rrContig"] = rr_contig
                session_item["ppg"] = ppg
                session_item["tsMs"] = ts_arr

                if rr:
                    os.makedirs(kubios_dir, exist_ok=True)
                    rr_name = f"session_{fmt_file_stamp(ts)}_{mode or 'unk'}.txt"
                    rr_path = os.path.join(kubios_dir, rr_name)
                    with open(rr_path, "w", encoding="utf-8") as rf:
                        for interval in rr:
                            rf.write(f"{int(interval)}\n")
                    kubios_files.append(rr_path)

            enriched_sessions.append(session_item)

    # 2. Full Raw JSON
    full_payload = {
        "exportedAt": datetime.now().isoformat(timespec="seconds"),
        "device": batch.get("device", "o65m"),
        "appVersion": batch.get("appVersion", ""),
        "totalRecords": len(history),
        "rawSessionCount": len(raw_by_ts),
        "sessions": enriched_sessions,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(full_payload, f, ensure_ascii=False, indent=2)

    return {
        "csv": csv_path,
        "json": json_path,
        "kubiosDir": kubios_dir if kubios_files else None,
        "kubiosCount": len(kubios_files),
        "totalRecords": len(history),
        "rawSessionCount": len(raw_by_ts),
    }



DAEMON_CSV_HEADERS = [
    "timestamp_ms",
    "datetime_local",
    "mode",
    "sleep_state",
    "rmssd_ms",
    "sdnn_ms",
    "pnn50_pct",
    "bpm",
    "valid_beats",
    "hz",
    "rr_count",
    "ppg_samples",
    "has_raw",
    "ch",
    "sleep_stage",
    "sleep_flag",
    "temp_c",
    "a1",
    "a2",
    "c12",
    "acc_max",
    "mot",
    "out",
    "agc",
]


def append_daemon_sync_csv(records: list[dict], out_dir: str) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "hrv_summary_daemon.csv")
    seen_ts: set[int] = set()
    file_exists = os.path.exists(csv_path) and os.path.getsize(csv_path) > 0
    if file_exists:
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as rf:
            for row in csv.DictReader(rf):
                try:
                    seen_ts.add(int(row.get("timestamp_ms") or 0))
                except ValueError:
                    pass

    saved = 0
    max_ts = 0
    with open(csv_path, "a", encoding="utf-8-sig", newline="") as wf:
        writer = csv.writer(wf)
        if not file_exists:
            writer.writerow(DAEMON_CSV_HEADERS)
        for rec in records:
            raw_ts = int(rec.get("ts") or 0)
            if raw_ts <= 0:
                continue
            ts_ms = raw_ts * 1000 if raw_ts < 100_000_000_000 else raw_ts
            if raw_ts > max_ts:
                max_ts = raw_ts
            if ts_ms in seen_ts:
                continue
            seen_ts.add(ts_ms)
            mode = "manual" if rec.get("man") else "auto"
            slp = rec.get("slp")
            sleep_state = "sleep" if slp == 1 else ("awake" if slp == 0 else "")
            writer.writerow([
                ts_ms,
                fmt_local_dt(ts_ms),
                mode,
                sleep_state,
                rec.get("rmssd"),
                rec.get("sdnn"),
                rec.get("pnn50"),
                rec.get("bpm"),
                rec.get("beats"),
                25,
                rec.get("pairs") or 0,
                1500,
                0,
                rec.get("ch"),
                rec.get("slp_s"),
                rec.get("slp_f"),
                rec.get("temp"),
                rec.get("a1"),
                rec.get("a2"),
                rec.get("c12"),
                rec.get("acc_max"),
                rec.get("mot"),
                rec.get("out"),
                rec.get("agc"),
            ])
            saved += 1

    return {"saved": saved, "last_ts": max_ts, "csv": csv_path}


def make_handler(out_dir: str):
    lock = threading.Lock()
    batches: dict[str, dict] = {}

    class HrvExportHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send_json(self, code: int, obj: dict) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def log_message(self, fmt: str, *args) -> None:
            pass  # keep terminal output clean

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(200, {"status": "ok", "outDir": out_dir})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            try:
                payload = self._read_json()
            except Exception as exc:
                self._send_json(400, {"error": f"invalid json: {exc}"})
                return

            if self.path == "/hrv-export/start":
                export_id = str(payload.get("exportId") or datetime.now().timestamp())
                with lock:
                    batches[export_id] = {
                        "device": payload.get("device", "o65m"),
                        "appVersion": payload.get("appVersion", ""),
                        "history": payload.get("history") or [],
                        "rawSessions": {},
                    }
                mode_label = "增量" if payload.get("incremental") else "全量"
                print(
                    f"[+] 开始接收导出 {export_id} ({mode_label}): 历史 {len(batches[export_id]['history'])} 条, "
                    f"待传原始波形 {payload.get('rawCount', 0)} 组"
                )
                self._send_json(200, {"ok": True, "exportId": export_id})
                return

            if self.path == "/hrv-export/session":
                export_id = str(payload.get("exportId") or "")
                ts = int(payload.get("ts") or 0)
                with lock:
                    batch = batches.get(export_id)
                    if batch is None:
                        self._send_json(404, {"error": "unknown exportId"})
                        return
                    batch["rawSessions"][ts] = {
                        "record": payload.get("record") or {},
                        "raw": payload.get("raw") or {},
                    }
                idx = int(payload.get("index") or 0) + 1
                total = int(payload.get("total") or 0)
                n_ppg = (payload.get("raw") or {}).get("sampleCount", 0)
                n_rr = len((payload.get("raw") or {}).get("rr") or [])
                print(f"    -> 收到波形 {idx}/{total} (ts={ts}, PPG={n_ppg}, RR={n_rr})")
                self._send_json(200, {"ok": True})
                return

            if self.path == "/hrv-export/finish":
                export_id = str(payload.get("exportId") or "")
                with lock:
                    batch = batches.pop(export_id, None)
                if batch is None:
                    self._send_json(404, {"error": "unknown exportId"})
                    return
                result = write_export_bundle(batch, out_dir)
                print(
                    f"[✓] 导出完成！共 {result['totalRecords']} 条汇总 / {result['rawSessionCount']} 组原始波形\n"
                    f"    CSV  : {result['csv']}\n"
                    f"    JSON : {result['json']}"
                )
                if result["kubiosDir"]:
                    print(f"    RR目录: {result['kubiosDir']} ({result['kubiosCount']} 个文件)")
                self._send_json(200, {"ok": True, **result})
                return

            if self.path == "/hrv-export/daemon-sync":
                records = payload.get("records") or []
                if not isinstance(records, list):
                    self._send_json(400, {"error": "records must be a list"})
                    return
                with lock:
                    res = append_daemon_sync_csv(records, out_dir)
                if res["saved"] > 0:
                    print(f"[✓] 守护进程静默同步 +{res['saved']} 条 (last_ts={res['last_ts']}) -> {res['csv']}")
                self._send_json(200, {"ok": True, **res})
                return

            self._send_json(404, {"error": "not found"})

    return HrvExportHandler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Listen port (default: {DEFAULT_PORT})")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help=f"Export output directory (default: {DEFAULT_OUT_DIR})")
    args = ap.parse_args()

    lan_ip = detect_lan_ip()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(args.out_dir))
    print(f"HRV 导出接收服务已启动：http://{lan_ip}:{args.port}")
    print(f"保存目录：{args.out_dir}")
    print("请在手表打开 HRV监测 -> 历史 -> 导出 -> 核对 IP 后点击「推送全部 Raw Data」（Ctrl+C 退出）\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止 HRV 导出接收服务。")
        server.server_close()


if __name__ == "__main__":
    main()
