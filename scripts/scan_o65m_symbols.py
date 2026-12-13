#!/usr/bin/env python3
"""
scan_o65m_symbols.py — Anchor & GH3026 PPG Sensor Scanner for miwear.watch.o65m (FW 3.110.078)
Usage: python3 scan_o65m_symbols.py <unpacked_vela_rtos.bin> --base 0x0C000000 [--offset 0]
"""
import argparse
import re
import struct

ANCHOR_GROUPS = {
    "1_core_vfs_mem": [
        b"mm_malloc", b"mm_free", b"fsync", b"opendir", b"readdir",
        b"property_get", b"property_get_int32", b"/data/canopus", b"modlib_insmod"
    ],
    "2_ui_timer_lvgl": [
        b"miwear-refresh", b"uv_timer_start", b"uv_timer_init",
        b"lv_obj_create", b"MiSans-Medium", b"screen_turn_on", b"MiWearScreen"
    ],
    "3_bt_l2_system": [
        b"update_from_bt_state", b"system_init_state", b"bt_adapter_get_state",
        b"WearPacket", b"lvx_notification_insert_message"
    ],
    "4_launcher_quickapp": [
        b"app_install", b"launcher_add", b"$app_require$", b"@app-module/"
    ],
    "5_ppg_gh3026_hrv": [
        b"gh3026", b"gh30x", b"goodix", b"sensor_hr", b"sensor_ppg",
        b"hrv", b"rr_interval", b"ibi", b"stress_algo", b"/dev/uorb/"
    ]
}


def scan_binary(path: str, base_addr: int, offset: int = 0):
    with open(path, "rb") as f:
        raw = f.read()

    if offset < 0 or offset >= len(raw):
        raise ValueError(f"offset {offset} out of range for file size {len(raw)}")
    data = raw[offset:]

    msp, reset_vec = struct.unpack_from("<II", data, 0)
    print(f"[*] File Size: {len(raw):,} bytes | Image Offset: 0x{offset:X} | Image Size: {len(data):,} bytes")
    print(f"[*] Base Address: 0x{base_addr:08X}")
    print(f"[*] Vector Table @ +0x00: MSP=0x{msp:08X}, Reset_Handler=0x{reset_vec:08X}")

    for group, needles in ANCHOR_GROUPS.items():
        print(f"\n=== {group} ===")
        for needle in needles:
            pattern = re.compile(b"[\\x20-\\x7e]{0,32}" + re.escape(needle) + b"[\\x20-\\x7e]{0,48}", re.IGNORECASE)
            matches = list(pattern.finditer(data))
            if not matches:
                continue
            print(f"  [needle={needle.decode('ascii', errors='replace')!r}] ({len(matches)} match(es))")
            for m in matches[:5]:
                file_off = m.start()
                vaddr = base_addr + file_off
                snippet = m.group(0).decode("ascii", errors="replace")
                ptr_bytes = struct.pack("<I", vaddr)
                xrefs = [base_addr + x.start() for x in re.finditer(re.escape(ptr_bytes), data)]
                xref_str = ", ".join(f"0x{x:08X}" for x in xrefs[:4]) if xrefs else "resolve via disassembly"
                print(f"    [0x{vaddr:08X}] {snippet!r:45s} -> Literal Pool XREFs: {xref_str}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", help="Path to unpacked Vela/NuttX binary")
    parser.add_argument("--base", type=lambda x: int(x, 0), default=0x0C000000, help="Flash base address")
    parser.add_argument("--offset", type=lambda x: int(x, 0), default=0, help="Byte offset of vector table in file")
    args = parser.parse_args()
    scan_binary(args.binary, args.base, args.offset)
