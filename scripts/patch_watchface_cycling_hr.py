#!/usr/bin/env python3
"""Patch Xiaomi Vela watchface (.bin) to add a Compass (0x18 -> HR Broadcast) cycling icon option.

Supports extracting stock 活力跃动 (120917345946/resource.bin) from firmware zip (--from-firmware)
or patching an arbitrary standalone watchface .bin file (--input).
"""

import argparse
from collections import Counter
import math
import os
import struct
import zipfile
import zlib

WF_MAGIC = 0x1234A55A
RLE_MAGIC = 0x5AA521E0
COMPASS_JUMP_CODE = 0x11870001  # 0x10070001 | (0x18 << 20), redirected to HR Broadcast by modded FW

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_ZIP_PATH = os.path.join(_REPO_ROOT, "3.110.078.zip")
VITAL_FLOW_SUFFIX = "120917345946/resource.bin"
VITAL_FLOW_TITLE_OFF = 0x3858
VITAL_FLOW_OLD_TITLE = (
    b"\x07\x00\x00\x00\x00\x00\x00\x00\x0a\x00\x00\x00\x0c\x00\x00\x00\x0c\x00\x00\x00"
    + b"Vital flow"
    + "活力跃动".encode("utf-8")
    + "活力躍動".encode("utf-8")
)
VITAL_FLOW_NEW_TITLE = (
    b"\x07\x00\x00\x00\x00\x00\x00\x00\x0a\x00\x00\x00\x0c\x00\x00\x00\x0c\x00\x00\x00"
    + b"Vital Bike"
    + "活力骑行".encode("utf-8")
    + "活力騎行".encode("utf-8")
)


def extract_romfs_file(romfs: bytes, target_suffix: str) -> tuple[str, bytes]:
    """Extract a regular file matching target_suffix from an uncompressed -rom1fs- image."""
    if romfs[:8] != b"-rom1fs-":
        raise ValueError("Invalid RomFS magic")
    root_off = (romfs.index(b"\x00", 16) + 16) & ~15

    def walk(pos: int, prefix: str = "") -> tuple[str, bytes] | None:
        while pos:
            next_hdr, spec, size, _ = struct.unpack_from(">IIII", romfs, pos)
            ftype = next_hdr & 7
            nxt = next_hdr & ~15
            name_end = romfs.index(b"\x00", pos + 16)
            name = romfs[pos + 16 : name_end].decode("utf-8", "replace")
            data_off = (name_end + 16) & ~15
            full = f"{prefix}/{name}" if prefix else name
            if name not in (".", ".."):
                if ftype == 1:
                    found = walk(spec, full)
                    if found is not None:
                        return found
                elif ftype == 2 and full.endswith(target_suffix):
                    return full, romfs[data_off : data_off + size]
            pos = nxt
        return None

    res = walk(root_off)
    if res is None:
        raise FileNotFoundError(f"{target_suffix} not found inside RomFS")
    return res


def rle_decompress(buf: bytes) -> bytes:
    """Decompress Xiaomi Vela RLE image payload (matches firmware 0x60f3203c)."""
    magic, hdr = struct.unpack_from("<II", buf, 0)
    if magic != RLE_MAGIC:
        raise ValueError(f"Bad RLE magic 0x{magic:08x}")
    blk = hdr & 0x0F
    out_len = (hdr >> 4) & 0xFFFFFF
    out = bytearray()
    i = 8
    while i < len(buf) and len(out) < out_len:
        ctrl = buf[i]
        i += 1
        if ctrl & 0x80:
            n = (ctrl & 0x7F) * blk
            out.extend(buf[i : i + n])
            i += n
        else:
            px = buf[i : i + blk]
            i += blk
            out.extend(px * ctrl)
    if len(out) != out_len:
        raise ValueError(f"RLE decoded {len(out)} bytes, expected {out_len}")
    return bytes(out)


def rle_compress(raw: bytes) -> bytes:
    """Compress raw bytes with blk=1 RLE (matches firmware rle_image_decompress)."""
    out = bytearray(struct.pack("<II", RLE_MAGIC, (len(raw) << 4) | 1))
    n = len(raw)
    i = 0
    while i < n:
        # Check for a repeat run >= 3 bytes (up to 127)
        b = raw[i]
        run = 1
        while i + run < n and run < 127 and raw[i + run] == b:
            run += 1
        if run >= 3:
            out.append(run)
            out.append(b)
            i += run
            continue

        # Otherwise gather a literal run (up to 127 bytes), stopping early if a repeat >= 3 begins
        lit_start = i
        i += 1
        while i < n and (i - lit_start) < 127:
            if i + 2 < n and raw[i] == raw[i + 1] == raw[i + 2]:
                break
            i += 1
        lit = raw[lit_start:i]
        out.append(0x80 | len(lit))
        out.extend(lit)

    compressed = bytes(out)
    if rle_decompress(compressed) != raw:
        raise AssertionError("RLE compress/decompress roundtrip mismatch")
    return compressed


def decode_i8_rgba(record_bytes: bytes) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """Decode a cf=0x10 (LV_COLOR_FORMAT_I8) watchface image record to RGBA tuples."""
    cf, fl, _, w, h, dlen = struct.unpack_from("<BBHHHI", record_bytes, 0)
    if cf != 0x10:
        raise ValueError(f"Expected cf=0x10 (I8), got 0x{cf:02x}")
    payload = record_bytes[12 : 12 + dlen]
    is_rle = ((fl >> 2) & 0x7) == 1
    raw = rle_decompress(payload) if is_rle else payload
    if len(raw) != 1024 + w * h:
        raise ValueError(f"Unexpected I8 payload length {len(raw)} for {w}x{h}")
    pal = [struct.unpack_from("<BBBB", raw, idx * 4) for idx in range(256)]
    indices = raw[1024 : 1024 + w * h]
    rgba = [(pal[p][2], pal[p][1], pal[p][0], pal[p][3]) for p in indices]
    return w, h, rgba


def encode_i8_rle(w: int, h: int, rgb: tuple[int, int, int], alpha_bytes: bytes) -> bytes:
    """Encode an alpha mask + solid RGB color into a cf=0x10 fl=0x04 RLE image record."""
    if len(alpha_bytes) != w * h:
        raise ValueError(f"Alpha size {len(alpha_bytes)} != {w}*{h}")
    r, g, b = rgb
    palette = bytearray(1024)
    for idx in range(256):
        struct.pack_into("<BBBB", palette, idx * 4, b, g, r, idx)
    raw = bytes(palette) + alpha_bytes
    rle_payload = rle_compress(raw)
    hdr = struct.pack("<BBHHHI", 0x10, 0x04, 0, w, h, len(rle_payload))
    return hdr + rle_payload


def _dist_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / denom
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    cx = ax + t * dx
    cy = ay + t * dy
    return math.hypot(px - cx, py - cy)


def _dist_ring(px: float, py: float, cx: float, cy: float, radius: float) -> float:
    return abs(math.hypot(px - cx, py - cy) - radius)


def render_bicycle_alpha(size: int) -> bytes:
    """Render a crisp, bold minimalist road-bicycle alpha mask of (size x size) bytes."""
    ss = 4  # 4x4 supersampling per pixel
    inv_ss = 1.0 / ss
    inv_size = 1.0 / size
    aa_px = 0.45 * inv_size  # crisp edge matched to stock watchface icons

    # Scale stroke weight slightly thicker at small picker sizes so lines stay sharp
    stroke_scale = 1.18 if size <= 42 else 1.0
    w_wheel = 0.032 * stroke_scale
    w_frame = 0.030 * stroke_scale
    w_bar = 0.027 * stroke_scale
    r_wheel = 0.185
    r_hub = 0.042 * stroke_scale

    # Key coordinates (normalized 0..1), scaled to fill ~86% width like stock Workouts icon
    rw_x, rw_y = 0.220, 0.720  # rear wheel
    fw_x, fw_y = 0.780, 0.720  # front wheel
    bb_x, bb_y = 0.455, 0.705  # bottom bracket
    sc_x, sc_y = 0.365, 0.430  # seat cluster
    ht_x, ht_y = 0.635, 0.370  # head tube top
    hc_x, hc_y = 0.655, 0.445  # fork crown

    segments = [
        (rw_x, rw_y, bb_x, bb_y, w_frame * 0.92),  # chainstay
        (rw_x, rw_y, sc_x, sc_y, w_frame * 0.92),  # seatstay
        (bb_x, bb_y, sc_x, sc_y, w_frame),         # seat tube
        (bb_x, bb_y, hc_x, hc_y, w_frame),         # down tube
        (sc_x, sc_y, ht_x, ht_y, w_frame),         # top tube
        (ht_x, ht_y, fw_x, fw_y, w_frame),         # head tube + fork
        (sc_x, sc_y, 0.330, 0.305, w_bar),         # seatpost
        (0.260, 0.300, 0.405, 0.300, w_bar * 1.15),# saddle
        (ht_x, ht_y, 0.612, 0.265, w_bar),         # steerer/stem riser
        (0.612, 0.265, 0.720, 0.265, w_bar),       # stem forward
        # Crisp road drop handlebar hook
        (0.720, 0.265, 0.780, 0.305, w_bar),
        (0.780, 0.305, 0.775, 0.365, w_bar),
        (0.775, 0.365, 0.715, 0.382, w_bar),
    ]

    out = bytearray(size * size)
    for py_i in range(size):
        for px_i in range(size):
            acc = 0.0
            for sy in range(ss):
                ny = (py_i + (sy + 0.5) * inv_ss) * inv_size
                for sx in range(ss):
                    nx = (px_i + (sx + 0.5) * inv_ss) * inv_size
                    d = min(
                        _dist_ring(nx, ny, rw_x, rw_y, r_wheel) - w_wheel,
                        _dist_ring(nx, ny, fw_x, fw_y, r_wheel) - w_wheel,
                        math.hypot(nx - rw_x, ny - rw_y) - r_hub * 0.75,
                        math.hypot(nx - fw_x, ny - fw_y) - r_hub * 0.75,
                        math.hypot(nx - bb_x, ny - bb_y) - r_hub,
                    )
                    for ax, ay, bx, by, hw in segments:
                        sd = _dist_segment(nx, ny, ax, ay, bx, by) - hw
                        if sd < d:
                            d = sd
                    # Smooth step across +/- aa_px
                    if d <= -aa_px:
                        cov = 1.0
                    elif d >= aa_px:
                        cov = 0.0
                    else:
                        cov = 0.5 - 0.5 * (d / aa_px)
                    acc += cov
            alpha = int(round((acc / (ss * ss)) * 255.0))
            out[py_i * size + px_i] = max(0, min(255, alpha))
    return bytes(out)


def find_style_markers(buf: bytes) -> list[int]:
    """Locate 0x80000000 style headers in the header region."""
    markers = []
    limit = min(len(buf), 0x2000)
    for o in range(0x60, limit, 4):
        if struct.unpack_from("<I", buf, o)[0] == 0x80000000:
            markers.append(o)
    return markers


def parse_section_table(buf: bytes, count: int, off: int) -> list[tuple[int, int, int, int]]:
    return [struct.unpack_from("<IIII", buf, off + i * 16) for i in range(count)]


def detect_theme_style(
    buf: bytes, sec2_entries: list[tuple[int, int, int, int]], sec9_entries: list[tuple[int, int, int, int]]
) -> tuple[tuple[int, int, int], int, int, int]:
    """Extract theme RGB color, (w1, h1), (w2, h2), and highlight UID from an existing 60B shortcut."""
    img_map = {uid: (foff, flen) for uid, _, foff, flen in sec2_entries}
    for _, _, foff, flen in sec9_entries:
        if flen == 60:
            img1_uid, _, _, img2_uid, hi_uid, w2, h2 = struct.unpack_from("<IIIIIHH", buf, foff + 36)
            if img2_uid in img_map and img1_uid in img_map:
                o1, l1 = img_map[img1_uid]
                o2, l2 = img_map[img2_uid]
                cf1, _, _, w1, h1, _ = struct.unpack_from("<BBHHHI", buf, o1)
                w2_dec, h2_dec, rgba = decode_i8_rgba(buf[o2 : o2 + l2])
                opaque_rgb = [(r, g, b) for r, g, b, a in rgba if a >= 220]
                if not opaque_rgb:
                    opaque_rgb = [(r, g, b) for r, g, b, a in rgba if a >= 128]
                rgb = Counter(opaque_rgb).most_common(1)[0][0]
                return rgb, w1, h1, hi_uid
    raise RuntimeError("Could not find a 60-byte I8 app shortcut to infer theme color")


def align4(buf: bytearray) -> None:
    rem = len(buf) & 3
    if rem:
        buf.extend(b"\x00" * (4 - rem))


def patch_watchface(
    raw_wf: bytes,
    new_id: str | None,
    new_label: str,
    jump_code: int,
    slot_pos: int,
    update_title: bool,
) -> tuple[bytes, dict]:
    """Append Compass->HR Broadcast Cycling choice to all editable styles without shifting existing offsets."""
    if struct.unpack_from("<I", raw_wf, 0)[0] != WF_MAGIC:
        raise ValueError("Invalid watchface binary magic (expected 0x1234a55a)")

    buf = bytearray(raw_wf)

    if new_id is not None:
        id_bytes = new_id.encode("ascii")
        if len(id_bytes) >= 64:
            raise ValueError("Watchface ID too long (max 63 bytes)")
        buf[0x28 : 0x28 + 64] = id_bytes + b"\x00" * (64 - len(id_bytes))

    title_updated = False
    if update_title and len(buf) >= VITAL_FLOW_TITLE_OFF + len(VITAL_FLOW_OLD_TITLE):
        if bytes(buf[VITAL_FLOW_TITLE_OFF : VITAL_FLOW_TITLE_OFF + len(VITAL_FLOW_OLD_TITLE)]) == VITAL_FLOW_OLD_TITLE:
            buf[VITAL_FLOW_TITLE_OFF : VITAL_FLOW_TITLE_OFF + len(VITAL_FLOW_NEW_TITLE)] = VITAL_FLOW_NEW_TITLE
            title_updated = True

    label_bytes = new_label.encode("utf-8")
    if len(label_bytes) > 35:
        raise ValueError("Label too long (max 35 UTF-8 bytes)")
    label_field = label_bytes + b"\x00" * (36 - len(label_bytes))

    markers = find_style_markers(buf)
    if not markers:
        raise RuntimeError("No style headers found")

    # Find global max UIDs across all styles so appended UIDs are strictly unique
    max_sec2_uid = 0x02000000
    max_sec9_uid = 0x09000000
    styles = []
    for mo in markers:
        secs = [struct.unpack_from("<II", buf, mo + 8 + i * 8) for i in range(10)]
        styles.append((mo, secs))
        c2, o2 = secs[2]
        c9, o9 = secs[9]
        if c2:
            for uid, _, _, _ in parse_section_table(buf, c2, o2):
                if uid > max_sec2_uid:
                    max_sec2_uid = uid
        if c9:
            for uid, _, _, _ in parse_section_table(buf, c9, o9):
                if uid > max_sec9_uid:
                    max_sec9_uid = uid

    next_sec2_uid = max_sec2_uid + 1
    next_sec9_uid = max_sec9_uid + 1

    # Cache rendered alpha masks by dimension
    alpha_cache: dict[int, bytes] = {}
    summary_styles = []

    for s_idx, (mo, secs) in enumerate(styles):
        c2, o2 = secs[2]
        c8, o8 = secs[8]
        c9, o9 = secs[9]
        if c8 == 0 or c9 == 0:
            continue

        sec2_entries = parse_section_table(buf, c2, o2)
        sec8_entries = parse_section_table(buf, c8, o8)
        sec9_entries = parse_section_table(buf, c9, o9)

        rgb, w1, hi_uid_dummy, hi_uid = detect_theme_style(buf, sec2_entries, sec9_entries)
        # Re-read w1, h1, w2, h2 directly from first 60B shortcut
        img_map = {uid: (foff, flen) for uid, _, foff, flen in sec2_entries}
        w1, h1, w2, h2 = 38, 38, 56, 56
        for _, _, foff, flen in sec9_entries:
            if flen == 60:
                i1, _, _, i2, _, sw2, sh2 = struct.unpack_from("<IIIIIHH", buf, foff + 36)
                if i1 in img_map and i2 in img_map:
                    _, _, _, w1, h1, _ = struct.unpack_from("<BBHHHI", buf, img_map[i1][0])
                    _, _, _, w2, h2, _ = struct.unpack_from("<BBHHHI", buf, img_map[i2][0])
                    break

        for sz in (w1, w2):
            if sz not in alpha_cache:
                alpha_cache[sz] = render_bicycle_alpha(sz)

        # 1. Append img1 and img2 records
        align4(buf)
        img1_uid = next_sec2_uid
        next_sec2_uid += 1
        img1_rec = encode_i8_rle(w1, h1, rgb, alpha_cache[w1])
        img1_off = len(buf)
        buf.extend(img1_rec)

        align4(buf)
        img2_uid = next_sec2_uid
        next_sec2_uid += 1
        img2_rec = encode_i8_rle(w2, h2, rgb, alpha_cache[w2])
        img2_off = len(buf)
        buf.extend(img2_rec)

        # 2. Append new 60-byte sec[9] record
        align4(buf)
        choice_uid = next_sec9_uid
        next_sec9_uid += 1
        choice_rec = label_field + struct.pack(
            "<IIIIIHH", img1_uid, jump_code, 0, img2_uid, hi_uid, w2, h2
        )
        assert len(choice_rec) == 60
        choice_off = len(buf)
        buf.extend(choice_rec)

        # 3. Append expanded sec[8] payloads
        new_sec8_entries = []
        for s8_uid, s8_res, s8_off, s8_len in sec8_entries:
            vals = list(struct.unpack_from(f"<{s8_len // 4}I", buf, s8_off))
            cnt = vals[0]
            items = vals[1 : 1 + cnt]
            if choice_uid not in items:
                ins = min(slot_pos, len(items))
                items.insert(ins, choice_uid)
            align4(buf)
            new_s8_off = len(buf)
            new_payload = struct.pack(f"<{1 + len(items)}I", len(items), *items)
            buf.extend(new_payload)
            new_sec8_entries.append((s8_uid, s8_res, new_s8_off, len(new_payload)))

        # 4. Append relocated sec[2], sec[8], sec[9] index tables (sorted by uid ascending)
        new_sec2_entries = sorted(
            sec2_entries
            + [
                (img1_uid, 0, img1_off, len(img1_rec)),
                (img2_uid, 0, img2_off, len(img2_rec)),
            ],
            key=lambda x: x[0],
        )
        new_sec8_entries = sorted(new_sec8_entries, key=lambda x: x[0])
        new_sec9_entries = sorted(
            sec9_entries + [(choice_uid, 0, choice_off, 60)],
            key=lambda x: x[0],
        )

        align4(buf)
        new_o2 = len(buf)
        for row in new_sec2_entries:
            buf.extend(struct.pack("<IIII", *row))

        new_o8 = len(buf)
        for row in new_sec8_entries:
            buf.extend(struct.pack("<IIII", *row))

        new_o9 = len(buf)
        for row in new_sec9_entries:
            buf.extend(struct.pack("<IIII", *row))

        # 5. Update style header descriptors for sec[2], sec[8], sec[9]
        struct.pack_into("<II", buf, mo + 8 + 2 * 8, len(new_sec2_entries), new_o2)
        struct.pack_into("<II", buf, mo + 8 + 8 * 8, len(new_sec8_entries), new_o8)
        struct.pack_into("<II", buf, mo + 8 + 9 * 8, len(new_sec9_entries), new_o9)

        summary_styles.append(
            {
                "style_idx": s_idx,
                "marker_off": mo,
                "rgb": rgb,
                "img1_uid": img1_uid,
                "img2_uid": img2_uid,
                "choice_uid": choice_uid,
                "slots": len(new_sec8_entries),
                "choices_per_slot": len(items),
            }
        )

    info = {
        "orig_size": len(raw_wf),
        "new_size": len(buf),
        "title_updated": title_updated,
        "styles_patched": summary_styles,
    }
    return bytes(buf), info


def write_png_rgba(path: str, width: int, height: int, rgba_rows: list[bytes]) -> None:
    """Write a pure-Python RGBA PNG image without external dependencies."""
    raw = b"".join(b"\x00" + row for row in rgba_rows)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def render_preview_png(patched_wf: bytes, summary: dict, out_png: str) -> None:
    """Render side-by-side 4x comparison of stock Workouts 56x56, custom 56x56, and custom 38x38."""
    st = summary["styles_patched"][0]
    mo = st["marker_off"]
    c2, o2 = struct.unpack_from("<II", patched_wf, mo + 8 + 2 * 8)
    c9, o9 = struct.unpack_from("<II", patched_wf, mo + 8 + 9 * 8)
    img_map = {uid: (foff, flen) for uid, _, foff, flen in parse_section_table(patched_wf, c2, o2)}

    # Stock Workouts icon from sec9[3]
    stock_img2_uid = None
    for uid, _, foff, flen in parse_section_table(patched_wf, c9, o9):
        if flen == 60:
            _, jump, _, i2, _, _, _ = struct.unpack_from("<IIIIIHH", patched_wf, foff + 36)
            if jump == 0x10F70001:
                stock_img2_uid = i2
                break

    panels = []
    for uid in [stock_img2_uid, st["img2_uid"], st["img1_uid"]]:
        if uid is None:
            continue
        foff, flen = img_map[uid]
        w, h, rgba = decode_i8_rgba(patched_wf[foff : foff + flen])
        panels.append((w, h, rgba))

    scale = 4
    pad = 24
    cell = 56 * scale
    total_w = pad + len(panels) * (cell + pad)
    total_h = cell + 2 * pad
    bg = (18, 20, 26, 255)

    canvas = [[bg for _ in range(total_w)] for _ in range(total_h)]
    for p_idx, (w, h, rgba) in enumerate(panels):
        ox = pad + p_idx * (cell + pad) + (cell - w * scale) // 2
        oy = pad + (cell - h * scale) // 2
        # Faint panel border
        bx0 = pad + p_idx * (cell + pad) - 4
        by0 = pad - 4
        for y in range(by0, by0 + cell + 8):
            canvas[y][bx0] = (55, 60, 75, 255)
            canvas[y][bx0 + cell + 7] = (55, 60, 75, 255)
        for x in range(bx0, bx0 + cell + 8):
            canvas[by0][x] = (55, 60, 75, 255)
            canvas[by0 + cell + 7][x] = (55, 60, 75, 255)
        for py in range(h):
            for px in range(w):
                r, g, b, a = rgba[py * w + px]
                # Alpha-blend onto dark watchface background
                af = a / 255.0
                cr = int(r * af + bg[0] * (1.0 - af))
                cg = int(g * af + bg[1] * (1.0 - af))
                cb = int(b * af + bg[2] * (1.0 - af))
                col = (cr, cg, cb, 255)
                for dy in range(scale):
                    row = canvas[oy + py * scale + dy]
                    for dx in range(scale):
                        row[ox + px * scale + dx] = col

    rows = [b"".join(struct.pack("BBBB", *px) for px in r) for r in canvas]
    write_png_rgba(out_png, total_w, total_h, rows)


def verify_patched_watchface(patched_wf: bytes, expected_id: str | None, jump_code: int, expected_label: str) -> None:
    """Validate headers, sorted tables, bounds, RLE icons, and expanded slot entries."""
    assert struct.unpack_from("<I", patched_wf, 0)[0] == WF_MAGIC
    wf_id = patched_wf[0x28 : 0x28 + 64].split(b"\x00", 1)[0].decode("ascii")
    if expected_id is not None:
        assert wf_id == expected_id, f"ID mismatch: {wf_id} != {expected_id}"

    markers = find_style_markers(patched_wf)
    assert markers, "No styles found"
    normal_count = 0
    for s_idx, mo in enumerate(markers):
        secs = [struct.unpack_from("<II", patched_wf, mo + 8 + i * 8) for i in range(10)]
        for sec_idx, (cnt, off) in enumerate(secs):
            assert off + cnt * 16 <= len(patched_wf), f"style[{s_idx}] sec[{sec_idx}] OOB"
            tbl = parse_section_table(patched_wf, cnt, off)
            uids = [row[0] for row in tbl]
            assert uids == sorted(uids), f"style[{s_idx}] sec[{sec_idx}] not sorted"
            assert len(uids) == len(set(uids)), f"style[{s_idx}] sec[{sec_idx}] duplicate UIDs"
            for uid, _, foff, flen in tbl:
                assert foff + flen <= len(patched_wf), f"UID 0x{uid:08x} OOB"

        c2, o2 = secs[2]
        c8, o8 = secs[8]
        c9, o9 = secs[9]
        if c8 == 0:
            continue
        normal_count += 1
        img_map = {uid: (foff, flen) for uid, _, foff, flen in parse_section_table(patched_wf, c2, o2)}
        sec9 = parse_section_table(patched_wf, c9, o9)
        matching = []
        for uid, _, foff, flen in sec9:
            if flen == 60:
                lbl = patched_wf[foff : foff + 36].split(b"\x00", 1)[0].decode("utf-8", "replace")
                i1, jmp, _, i2, hi, w, h = struct.unpack_from("<IIIIIHH", patched_wf, foff + 36)
                if jmp == jump_code and lbl == expected_label:
                    matching.append((uid, i1, i2, hi, w, h))
        assert len(matching) == 1, f"Expected 1 matching shortcut in style[{s_idx}], got {len(matching)}"
        new_uid, i1, i2, hi, w, h = matching[0]
        assert i1 in img_map and i2 in img_map and hi in img_map
        w1, h1, _ = decode_i8_rgba(patched_wf[img_map[i1][0] : img_map[i1][0] + img_map[i1][1]])
        w2, h2, _ = decode_i8_rgba(patched_wf[img_map[i2][0] : img_map[i2][0] + img_map[i2][1]])
        assert (w2, h2) == (w, h) and w1 > 0 and h1 > 0

        for s8_uid, _, s8_off, s8_len in parse_section_table(patched_wf, c8, o8):
            vals = struct.unpack_from(f"<{s8_len // 4}I", patched_wf, s8_off)
            assert vals[0] * 4 + 4 == s8_len, f"slot 0x{s8_uid:08x} size mismatch"
            assert new_uid in vals[1:], f"slot 0x{s8_uid:08x} missing new choice 0x{new_uid:08x}"

    assert normal_count > 0, "No normal editable styles verified"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-firmware", nargs="?", const=DEFAULT_ZIP_PATH, help="Extract 活力跃动 from firmware zip")
    src.add_argument("--input", help="Input standalone watchface .bin file")
    ap.add_argument("--output", required=True, help="Output patched watchface .bin file")
    ap.add_argument("--new-id", default="120917345996", help="New watchface ID (use '' to keep original)")
    ap.add_argument("--label", default="骑行广播", help="Shortcut label inside watchface editor")
    ap.add_argument("--jump-code", type=lambda s: int(s, 0), default=COMPASS_JUMP_CODE, help="Shortcut jump code")
    ap.add_argument("--slot-pos", type=int, default=1, help="Insert index in slot choice list (default: 1)")
    ap.add_argument("--no-title-update", action="store_true", help="Do not modify 活力跃动 title in-place")
    ap.add_argument("--preview-png", help="Optional path to save 4x icon comparison PNG")
    args = ap.parse_args()

    if args.from_firmware:
        with zipfile.ZipFile(args.from_firmware) as zf:
            wf_romfs = zf.read("vela_watchface.bin")
        src_name, raw_wf = extract_romfs_file(wf_romfs, VITAL_FLOW_SUFFIX)
        print(f"Extracted {src_name} ({len(raw_wf)} B) from {args.from_firmware}")
    else:
        with open(args.input, "rb") as f:
            raw_wf = f.read()
        print(f"Loaded {args.input} ({len(raw_wf)} B)")

    new_id = args.new_id if args.new_id else None
    patched, summary = patch_watchface(
        raw_wf=raw_wf,
        new_id=new_id,
        new_label=args.label,
        jump_code=args.jump_code,
        slot_pos=args.slot_pos,
        update_title=not args.no_title_update,
    )
    verify_patched_watchface(patched, new_id, args.jump_code, args.label)

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "wb") as f:
        f.write(patched)

    print(
        f"Patched -> {args.output} ({summary['orig_size']} -> {summary['new_size']} B), "
        f"styles={len(summary['styles_patched'])}, title_updated={summary['title_updated']}"
    )
    for st in summary["styles_patched"]:
        print(
            f"  Style[{st['style_idx']}] @0x{st['marker_off']:04x}: "
            f"RGB={st['rgb']} img1=0x{st['img1_uid']:08x} img2=0x{st['img2_uid']:08x} "
            f"choice=0x{st['choice_uid']:08x} slots={st['slots']}x{st['choices_per_slot']} choices"
        )

    if args.preview_png:
        render_preview_png(patched, summary, args.preview_png)
        print(f"Saved preview PNG -> {args.preview_png}")


if __name__ == "__main__":
    main()
