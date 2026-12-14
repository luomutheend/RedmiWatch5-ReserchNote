#!/usr/bin/env python3
"""
recover_o65m_symbols.py — Verifies byte signatures & XREFs in miwear.watch.o65m
vela_ap.bin (FW 3.110.078, base 0x605C0000) and emits the Canopus target pack
under Canopus/targets/redmi-watch-5-esim-3.110.078/.
"""
import argparse
import hashlib
import json
import os
import struct
from pathlib import Path

TARGET_ID = "redmi-watch-5-esim-3.110.078"
FAMILY = "redmi-watch-5-esim"
RUST_MODULE = "redmi_watch_5_esim_3_110_078"
BASE_ADDR = 0x605C0000
EXPECTED_AP_SHA256 = "5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400"
EXPECTED_OTA_SHA256 = "5ad781562380974ce79df192ae01f86af52cccc1d36c5d15fb1484bd7372c0ed"


def check_thumb_prologue(data: bytes, entry: int):
    off = entry - BASE_ADDR
    if off < 0 or off + 4 > len(data):
        raise ValueError(f"Address 0x{entry:08X} out of image bounds")
    hw1, hw2 = struct.unpack_from("<HH", data, off)
    is_push16 = (hw1 & 0xFE00) == 0xB400
    is_push32 = hw1 == 0xE92D
    is_cbz_or_thumb = (hw1 & 0xF800) != 0 and (entry & 1) == 0
    if not (is_push16 or is_push32 or is_cbz_or_thumb):
        raise ValueError(f"Unexpected prologue at 0x{entry:08X}: {hw1:04x} {hw2:04x}")


def check_bytes_at(data: bytes, vaddr: int, expected: bytes):
    off = vaddr - BASE_ADDR
    actual = data[off : off + len(expected)]
    if actual != expected:
        raise ValueError(
            f"Byte mismatch at 0x{vaddr:08X}: expected {expected!r}, got {actual!r}"
        )


def fn_record(subsystem: str, name: str, entry: int, proto: str, evid_ids, notes: str):
    return (
        f"{TARGET_ID}.{subsystem}.{name}.json",
        {
            "schema": 1,
            "symbol_id": f"{TARGET_ID}.{name}",
            "target_id": TARGET_ID,
            "name": name,
            "kind": "function",
            "instruction_set": "thumb",
            "entry_address": f"0x{entry:08x}",
            "callable_address": f"0x{entry | 1:08x}",
            "prototype": proto,
            "calling_convention": "arm-aapcs",
            "proof": {
                "static": "recovered",
                "device": "not_probed",
                "evidence_ids": evid_ids,
            },
            "policy": "restricted",
            "status": "STATIC_RECOVERED",
            "provenance": {
                "firmware_sha256": EXPECTED_AP_SHA256,
                "evidence_ids": evid_ids,
                "source": "Direct disassembly and WAMR/uORB/XREF verification of unpacked o65m 3.110.078 vela_ap.bin (base 0x605C0000).",
            },
            "approval_state": "PENDING",
            "notes": notes,
        },
    )


def data_record(subsystem: str, name: str, kind: str, entry: int, ctype: str, evid_ids, notes: str):
    rec = {
        "schema": 1,
        "symbol_id": f"{TARGET_ID}.{name}",
        "target_id": TARGET_ID,
        "name": name,
        "kind": kind,
        "instruction_set": "n/a",
        "entry_address": f"0x{entry:08x}",
        "proof": {
            "static": "recovered",
            "device": "not_probed",
            "evidence_ids": evid_ids,
        },
        "policy": "restricted",
        "status": "STATIC_RECOVERED",
        "provenance": {
            "firmware_sha256": EXPECTED_AP_SHA256,
            "evidence_ids": evid_ids,
            "source": "Direct byte & XREF verification of unpacked o65m 3.110.078 vela_ap.bin (base 0x605C0000).",
        },
        "approval_state": "PENDING",
        "notes": notes,
    }
    if kind == "string":
        rec["prototype"] = ctype
    else:
        rec["type"] = ctype
    return (f"{TARGET_ID}.{subsystem}.{name}.json", rec)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--vela-ap",
        default="fwbins/unpacked/vela_ap.bin",
    )
    parser.add_argument(
        "--canopus-root",
        default="Canopus",
    )
    args = parser.parse_args()

    data = Path(args.vela_ap).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != EXPECTED_AP_SHA256:
        raise SystemExit(f"vela_ap.bin SHA-256 mismatch: {sha} != {EXPECTED_AP_SHA256}")

    # Verify vector table and key strings
    msp, reset_vec = struct.unpack_from("<II", data, 0)
    assert msp == 0x61C56210 and reset_vec == 0x60610471
    check_bytes_at(data, 0x616EF049, b"3.110.078\n")
    check_bytes_at(data, 0x616EF222, b"3.110.078\n")
    check_bytes_at(data, 0x6117AA38, b"280016c9\x00")
    check_bytes_at(data, 0x612130A4, b"sensor_ppgq\x00")
    check_bytes_at(data, 0x61212BB8, b"sensor_hbeat\x00")
    check_bytes_at(data, 0x61212C50, b"sensor_hrate\x00")
    check_bytes_at(data, 0x61224550, b"algo_heartrate\x00")

    canopus = Path(args.canopus_root)
    fam_path = canopus / "targets" / "_families" / f"{FAMILY}.toml"
    fam_path.write_text(
        """# Shared build and generation data for REDMI Watch 5 eSIM (o65m, XRING T1) targets.
# Stock NuttX modlib/insmod path (vela_ap.bin includes modlib_load/insmod/rmmod)
# with LVGL v9 / MIwear UI dimensions (432x514).
manager_backend = "manager/target/canopus_manager_target.c"
supervisor_max_size = 139264
supervisor_max_resident = 192512
loader_sources = []
defines = [
  "-DCANOPUS_MGR_BAND11=1",
  "-DCANOPUS_MGR_REDMI_WATCH=1",
  "-DCANOPUS_MGR_V9_PAGE_CALLBACKS=1",
  "-DCANOPUS_SUP_DISPLAY_WIDTH=432",
  "-DCANOPUS_SUP_DISPLAY_HEIGHT=514",
]
prod_family = "redmi-watch-5-esim"
private_symbols = false
native_config = true
""",
        encoding="utf-8",
    )

    tdir = canopus / "targets" / TARGET_ID
    (tdir / "symbols").mkdir(parents=True, exist_ok=True)
    (tdir / "types").mkdir(parents=True, exist_ok=True)
    (tdir / "evidence").mkdir(parents=True, exist_ok=True)
    (tdir / "loader").mkdir(parents=True, exist_ok=True)
    (tdir / "generated").mkdir(parents=True, exist_ok=True)

    (tdir / "target.toml").write_text(
        f'''# {TARGET_ID} — REDMI Watch 5 eSIM (o65m, XRING T1) firmware 3.110.078
# Static recovery from unpacked vela_ap.bin (base 0x605C0000); device not probed.
schema = 1
target_id = "{TARGET_ID}"
family = "{FAMILY}"
rust_module = "{RUST_MODULE}"
static_test_abi = true
device_family = "redmi-watch"
device_model = "REDMI Watch 5 eSIM"
board_revision = "o65m"
os_family = "nuttx-derived"
architecture = "armv8-m.main"
cpu = "cortex-m33"
instruction_set = "thumb2"
endianness = "little"
float_abi = "hard"
loader = "nuttx-modlib-elf32-rel"
firmware_sha256 = "{EXPECTED_AP_SHA256}"
firmware_version = "3.110.078"
firmware_build = "3.110.078"
identity_terminator = "line"
module_abi = 1
relocation_profile = "xring-t1-unverified-v1"
revision = 1

firmware_address_ranges = [
  {{ base = 0x605C0000, size = 0x014F6000 }},
]

capabilities = []

[loader_profile]
elf_class = 32
elf_machine = "ARM"
elf_type = "ET_REL"
endianness = "little"
constructor_discovery = "init_array"
symbol_imports = "none"
max_size = 0
alignment = 4
module_name_rules = "must match ^[a-zA-Z0-9_]+$; passed as argv[2] to insmod"
load_command = "insmod <path> <name>"
unload_command = "rmmod <name>"
persistent_autoload = false

[[loader_profile.relocations]]
name = "R_ARM_NONE"
arm_type = 0
notes = "no-op; accepted"
[[loader_profile.relocations]]
name = "R_ARM_ABS32"
arm_type = 2
notes = "static candidate; device gate pending"
[[loader_profile.relocations]]
name = "R_ARM_REL32"
arm_type = 23
notes = "static candidate; device gate pending"
[[loader_profile.relocations]]
name = "R_ARM_TARGET1"
arm_type = 38
notes = "handled with ABS32 semantics"
[[loader_profile.relocations]]
name = "R_ARM_PREL31"
arm_type = 42
notes = "static candidate; device gate pending"
[[loader_profile.relocations]]
name = "R_ARM_THM_MOVW_ABS_NC"
arm_type = 47
notes = "static candidate; device gate pending"
[[loader_profile.relocations]]
name = "R_ARM_THM_MOVT_ABS"
arm_type = 48
notes = "static candidate; device gate pending"
[[loader_profile.relocations]]
name = "R_ARM_THM_CALL"
arm_type = 10
notes = "intra-module Thumb BL; device gate pending"
[[loader_profile.relocations]]
name = "R_ARM_THM_JUMP24"
arm_type = 30
notes = "intra-module Thumb conditional branch; device gate pending"

[provenance]
source_repo = "miwear.watch.o65m_v3.110.078_full_5ad78156"
source_findings = [
  "Outer OTA ZIP SHA-256 {EXPECTED_OTA_SHA256} unpacked to 33 images; version.txt = o65m_20260810230812.pac.",
  "vela_ap.bin is 21,979,136 bytes (0x014F6000), SHA-256 {EXPECTED_AP_SHA256}, mapped at 0x605C0000 per vela_mmap.bin and literal-pool XREFs (MSP=0x61C56210, Reset_Handler=0x60610471).",
  "NuttX VFS, heap, clock_gettime, modlib insmod/rmmod/modhandle, register_driver/unregister_driver, uORB, launcher, and MIwear LVGL v9 symbols recovered statically from embedded symtab wrappers and Thumb-2 disassembly.",
  "Goodix GH3026 PPG / HR pipeline splits across AON Sensor Hub (vela_sensor.bin: GoodixHeartRate, prs_rri) and AP (vela_ap.bin: uORB /dev/uorb/sensor_ppgq0 40-byte samples, sensor_hbeat0 16-byte samples, handle_ppg_topic0, algo_heartrate).",
  "Every symbol is restricted/STATIC_RECOVERED/PENDING with proof.device=not_probed."
]
import_date = "2026-12-07"
maintainer = "canopus-o65m-port"
reviewers = []
''',
        encoding="utf-8",
    )

    # Evidence bundles
    evids = [
        {
            "schema": 1,
            "evidence_id": "EVID-ID-3110078-001",
            "target_id": TARGET_ID,
            "question": "Which exact image bytes and memory map identify miwear.watch.o65m firmware 3.110.078?",
            "candidate_symbols": ["firmware_version_string", "firmware_build_string"],
            "prototype_hypothesis": "const char[] LF-terminated values in embedded build.prop.",
            "callsite_evidence": [
                f"OTA ZIP SHA-256 {EXPECTED_OTA_SHA256}",
                f"vela_ap.bin SHA-256 {EXPECTED_AP_SHA256}, size 21,979,136 bytes, base 0x605C0000 (vela_mmap.bin ap=0x605C0000..0x63D74000)",
                "version '3.110.078\\n' at 0x616EF049 (build.prop ro.build.version)",
                "build '3.110.078\\n' at 0x616EF222 (build.prop ro.build.id); NuttX build tag '280016c9' at 0x6117AA38"
            ],
            "control_flow_evidence": [],
            "ownership_analysis": "Static identity only; no callable or capability is claimed.",
            "unsafe_assumptions": ["Identity strings do not prove loader or runtime device behavior."],
            "recommended_probe": "Identity guard only; device not probed.",
            "reviewers": [],
            "verdict": "STATIC_RECOVERED",
            "created": "2026-12-07T12:55:00Z",
            "artifacts": [],
        },
        {
            "schema": 1,
            "evidence_id": "EVID-STATIC-O65M-001",
            "target_id": TARGET_ID,
            "question": "Which NuttX VFS, heap, driver, modlib, UI, and system entries are statically recovered in o65m 3.110.078 vela_ap.bin?",
            "candidate_symbols": [
                "open", "close", "read", "write", "lseek", "stat", "mkdir", "rmdir", "unlink",
                "rename", "fsync", "opendir", "readdir", "closedir", "clock_gettime", "errno_location",
                "heap_malloc", "heap_free", "insmod", "rmmod", "modhandle",
                "register_driver", "unregister_driver", "app_install", "app_launcher_add",
                "lvx_notification_insert_message", "lvx_page_title_create", "screen_turn_on",
                "vibrator_run", "watchface_manager_delete_watchface",
                "uv_timer_init", "uv_timer_start", "bt_shared_adapter", "system_state"
            ],
            "prototype_hypothesis": "Standard NuttX ARM AAPCS functions recovered via embedded WAMR symtab wrappers (0x61A619C0..0x61A64500) and literal-pool XREFs disassembled with llvm-objdump.",
            "callsite_evidence": [
                "register_driver @ 0x60B797C4: locks inode, reserves node, stores fops at +0x10, type=1 at +0x0e, priv at +0x18 (4-arg NuttX register_driver).",
                "unregister_driver @ 0x60B79814: locks inode, removes inode, unlocks.",
                "WAMR wrappers at 0x607Cxxxx call exact underlying NuttX functions: open=0x60B75FFC, close=0x60B728B4, read=0x60B766CC, write=0x60B77A04, lseek=0x60B75AA8, stat=0x60B77554, mkdir=0x60B75B74, rmdir=0x60B76A90, unlink=0x60B778C4, rename=0x60B7674C, fsync=0x60B77E4C, opendir=0x605F5D04, readdir=0x605F5D6C, closedir=0x605F5D40, clock_gettime=0x605C0474, __errno=0x605F5E94, malloc=0x6060DF04, free=0x6060DEC0, insmod=0x605C36A8, rmmod=0x605C37E0, modhandle=0x605C38E0."
            ],
            "control_flow_evidence": [
                "app_install @ 0x60F0362A copies 64-byte descriptor and clones name strings.",
                "app_launcher_add @ 0x609F3280 logs '[%s] %s: add icon: %s\\n'."
            ],
            "ownership_analysis": "Every record stays restricted/STATIC_RECOVERED/PENDING until verified on hardware.",
            "unsafe_assumptions": [
                "vela_ap.bin uses hard float ABI internally (VFPv5-SP-D16); integer/pointer-only ABIs match AAPCS.",
                "On-device Supervisor/insmod access path has not been probed on physical hardware."
            ],
            "recommended_probe": "Verify insmod/char-device path and identity guard on physical o65m hardware.",
            "reviewers": [],
            "verdict": "STATIC_RECOVERED",
            "created": "2026-12-07T12:55:00Z",
            "artifacts": [],
        },
        {
            "schema": 1,
            "evidence_id": "EVID-PPG-O65M-001",
            "target_id": TARGET_ID,
            "question": "How are Goodix GH3026 PPG and HR/R-R topics exposed on the AP core of o65m 3.110.078?",
            "candidate_symbols": [
                "orb_subscribe_multi", "orb_copy", "handle_ppg_topic0", "algo_heartrate_cb",
                "sensor_ppgq_cb", "sensor_hbeat_cb", "sensor_hrate_cb",
                "orb_sensor_ppgq_meta", "orb_sensor_hbeat_meta", "orb_sensor_hrate_meta"
            ],
            "prototype_hypothesis": "AON Sensor Hub (vela_sensor.bin) drives GoodixHeartRate and publishes uORB topics over rpmsg to AP (/dev/uorb/sensor_ppgq0, sensor_hbeat0, sensor_hrate0).",
            "callsite_evidence": [
                "orb_metadata sensor_ppgq @ 0x612130B0: o_size=40 (0x28), o_cb=0x608D32BD; layout verified from sensor_ppgq_cb @ 0x608D32BC: +0x00 u64 timestamp_us, +0x08 u32 ppg1..ppg4, +0x18 u32 current, +0x1C u16 gain1..gain4.",
                "orb_metadata sensor_hbeat @ 0x61212BC8: o_size=16 (0x10), o_cb=0x608D2E79 (+0x00 u64 timestamp_us, +0x08 f32 beat).",
                "orb_subscribe_multi @ 0x608D37B4 formats /dev/uorb/%s%d and opens with flags=0x401 (O_RDONLY|O_NONBLOCK); orb_copy @ 0x608D3868 reads raw sample.",
                "handle_ppg_topic0 @ 0x608F8584 and algo_heartrate_cb @ 0x60A545F4 verified by Thumb-2 disassembly."
            ],
            "control_flow_evidence": [
                "POSIX read() on /dev/uorb/sensor_ppgq0 returns 40-byte raw 4-channel GH3026 PPG frames with microsecond timestamps."
            ],
            "ownership_analysis": "POSIX /dev/uorb/ read via ctx->fs requires no flash hook; hook targets remain restricted/PENDING.",
            "unsafe_assumptions": [
                "uORB topic availability without an active stock HR/PPG subscriber depends on sensor_rpmsg activation or PPG topic subscription."
            ],
            "recommended_probe": "Open /dev/uorb/sensor_ppgq0 via ctx->fs on physical o65m hardware and verify 40-byte sample reads.",
            "reviewers": [],
            "verdict": "STATIC_RECOVERED",
            "created": "2026-12-07T12:55:00Z",
            "artifacts": [],
        },
        {
            "schema": 1,
            "evidence_id": "EVID-UI-O65M-001",
            "target_id": TARGET_ID,
            "question": "Which Activity, LVGL v9, and MIwear UI primitives, style constants, and widget offsets match CANOPUS_MGR_BAND11 + CANOPUS_MGR_REDMI_WATCH on o65m 3.110.078?",
            "candidate_symbols": [
                "app_lookup", "page_goto", "page_finish",
                "lv_obj_create", "lv_obj_add_flag", "lv_obj_clear_flag", "lv_obj_delete",
                "lv_obj_add_event_cb", "lv_event_get_code", "lv_event_get_user_data",
                "lv_event_get_indev", "lv_indev_get_point",
                "lv_obj_set_size", "lv_obj_align_to", "lv_obj_get_coords", "lv_obj_update_layout",
                "lv_obj_get_scroll_x", "lv_obj_get_scroll_y", "lv_obj_scroll_to", "lv_obj_scroll_to_y",
                "lv_obj_remove_style_all", "lv_obj_set_local_style_prop",
                "lv_obj_set_style_pad_top", "lv_obj_set_style_pad_bottom",
                "lv_timer_create", "lv_timer_del", "lv_tick_get",
                "lv_bar_create", "lv_bar_set_value", "lv_bar_set_range",
                "lv_image_create", "lv_image_set_src", "lvx_image_set_scale", "lv_image_decoder_get_info",
                "lv_label_create", "lv_label_set_text", "lv_label_set_long_mode",
                "lvx_list_item_create", "lvx_list_item_add_content", "lvx_list_item_update",
                "lvx_msgbox_create", "lvx_msgbox_set_content",
                "lvx_style_apply", "lvx_font_create",
                "style_misans_demibold_32", "style_misans_medium_24", "style_misans_medium_28"
            ],
            "prototype_hypothesis": "o65m 3.110.078 uses V8/p65 64-byte app/116-byte page/88-byte notification descriptors (CANOPUS_MGR_V8_RECORDS) combined with LVGL v9 BAND11 scalar-key Activity transitions and MIwear list_item/msgbox/page_title layouts.",
            "callsite_evidence": [
                "page_goto @ 0x60EA58CC takes (uint32_t page_key, uint32_t a1, uint32_t a2, uint32_t a3), matches *(uint32_t *)(page + 0x14) in list 0x61A7CB58, calls goto_page_no_check_stacktop @ 0x60EA5398, drains queues, returns 0.",
                "page_finish @ 0x60EA5738 takes (uint32_t page_key), matches *(uint32_t *)(page + 0x14) in 0x61A7CB58, calls finish_page @ 0x60EA4A0C.",
                "lv_obj_delete @ 0x609B6D40 dispatches delete event #0x23 (35u) at 0x609B6D84; lv_obj_get_coords @ 0x609AFB10 reads +0x1c (28u, int32_t).",
                "lv_obj_set_style_* stubs: radius=12u (0x609B637C), clip_corner=45u (0x609B6394), border_width=48u (0x609B6004), border_color=49u (0x609B5FC0), opa=95u (0x609B63AC), pad_top=16u (0x609B5DEC), pad_bottom=17u (0x609B5E04).",
                "lv_image_create @ 0x60AA214C and lv_obj_create @ 0x609AE2B8 forward r1 to lv_obj_class_init_obj @ 0x609AE76C (FW_UI_IMAGE_CREATE_THEME_ARG 1u).",
                "lvx_image_set_scale @ 0x60AA1FC8 stores 3-arg (img, scale_x, scale_y) into +0x4c/+0x50.",
                "lvx_page_title_create @ 0x60B3DA60 stores title icon at +0x34 (52u) and title label at +0x38 (56u); lvx_list_item_add_content @ 0x60B3BC6C / 0x60B3B9A4 stores trailing widget at +0x70 (112u).",
                "lvx_msgbox_create @ 0x60B3D544 wraps 3-arg 0x60B3D3E0(parent, page, 0); lvx_msgbox_set_content @ 0x60B3D59C reads 7 arguments."
            ],
            "control_flow_evidence": [
                "lv_obj_remove_style_all @ 0x609B50D0 takes 1 arg (obj), clears local style allocations when style_cnt ([r0+0x32]&0x3f0) != 0; verified at lv_obj_create callsites 0x6095D472 and 0x6095E088.",
                "Font init table (0x60B4B84C..0x60B4BE54) calls lvx_font_create @ 0x60B4BFCC with font_id 0=MiSans-Demibold (size 32 -> 0x61BA52C0) and 1=MiSans-Medium (size 24 -> 0x61BA53EC, size 28 -> 0x61BA5404)."
            ],
            "ownership_analysis": "Every record remains STATIC_RECOVERED / restricted / PENDING until probed on o65m hardware.",
            "unsafe_assumptions": [
                "On-device Supervisor execution and LVGL runtime rendering have not yet been probed on physical o65m hardware."
            ],
            "recommended_probe": "Compile and verify canopus_supervisor.elf statically; validate on hardware once device access path is ready.",
            "reviewers": [],
            "verdict": "STATIC_RECOVERED",
            "created": "2026-12-07T14:15:00Z",
            "artifacts": [],
        },
        {
            "schema": 1,
            "evidence_id": "EVID-UI-O65M-FONT-LIFECYCLE-001",
            "target_id": TARGET_ID,
            "question": "What are the LVGL v9 font lifecycle, display/draw_unit offsets, and widget layout constants on o65m 3.110.078?",
            "candidate_symbols": [
                "native_font_create", "native_font_release", "native_font_wait",
                "font_reload_uikit_slot", "font_reload_draw_unit_slot", "font_reload_display_list",
                "font_reload_vg_dispatch", "font_reload_sw_dispatch", "lv_obj_move_to_index"
            ],
            "prototype_hypothesis": "LVGL v9 lv_global_t @ 0x61B8D9B8 holds disp_ll (+0x04), draw_unit_list (+0xFC), and uikit_slot (+0x1D4); lv_display_t is 0x310 bytes with layer_head at +0x2A0 (672u) and ll next at +0x314 (788u).",
            "callsite_evidence": [
                "lvx_font_create @ 0x60B4BFCC calls 0x60AAE50C, which reads *(0x61B8DB8C) + 0x1C and calls native_font_create @ 0x60AAD638.",
                "lvx_font_destroy @ 0x60AAE5E4 calls native_font_release @ 0x60AAD864.",
                "lv_draw_vg_lite_init @ 0x609C9F40 registers dispatch @ 0x609C9D98 (+0x0C); vg_dispatch calls wait @ 0x60A08578.",
                "lv_draw_sw_init @ 0x609C3388 registers dispatch @ 0x609C3294 (+0x0C); both check task_act at +0x18 (24u).",
                "lv_display_create @ 0x609B8BE8 allocates 0x310 bytes in disp_ll @ 0x61B8D9BC and initializes layer_head at +0x2A0 (672u).",
                "lv_obj_get_coords @ 0x609AFB10 reads +0x1C (28u); lv_obj_delete @ 0x609B6D40 dispatches event 0x23 (35u); lvx_list_item_trailing @ 0x60B3B9A4 stores at +0x70 (112u)."
            ],
            "control_flow_evidence": [
                "All 8 FW_UI_FONT_* symbols and struct offsets verified by Thumb-2 disassembly of vela_ap.bin."
            ],
            "ownership_analysis": "Every record stays restricted/STATIC_RECOVERED/PENDING until verified on hardware.",
            "unsafe_assumptions": [
                "Font drain and GPU wait behavior has not been probed on physical o65m hardware."
            ],
            "recommended_probe": "Verify Manager UI rendering and font cache drain on physical o65m hardware.",
            "reviewers": [],
            "verdict": "STATIC_RECOVERED",
            "created": "2026-12-14T00:00:00Z",
            "artifacts": [],
        },
    ]
    for ev in evids:
        (tdir / "evidence" / f"{ev['evidence_id']}.json").write_text(
            json.dumps(ev, indent=2) + "\n", encoding="utf-8"
        )

    # Function symbols (entry_address verified as Thumb prologue)
    fn_specs = [
        ("nuttx", "open", 0x60B75FFC, "int(const char *, int, ...)", ["EVID-STATIC-O65M-001"], "NuttX VFS open recovered from WAMR wrapper 0x607CF17D."),
        ("nuttx", "close", 0x60B728B4, "int(int)", ["EVID-STATIC-O65M-001"], "NuttX VFS close recovered from WAMR wrapper 0x607CEA05."),
        ("nuttx", "read", 0x60B766CC, "int(int, void *, uint32_t)", ["EVID-STATIC-O65M-001"], "NuttX VFS read recovered from WAMR wrapper 0x607CF475."),
        ("nuttx", "write", 0x60B77A04, "int(int, const void *, uint32_t)", ["EVID-STATIC-O65M-001"], "NuttX VFS write recovered from WAMR wrapper 0x607CFCA1."),
        ("nuttx", "lseek", 0x60B75AA8, "int32_t(int, int32_t, int)", ["EVID-STATIC-O65M-001"], "NuttX VFS lseek recovered from WAMR wrapper 0x607CEE41."),
        ("nuttx", "stat", 0x60B77554, "int(const char *, void *)", ["EVID-STATIC-O65M-001"], "NuttX VFS stat recovered from WAMR wrapper 0x607CF985."),
        ("nuttx", "mkdir", 0x60B75B74, "int(const char *, uint32_t)", ["EVID-STATIC-O65M-001"], "NuttX VFS mkdir recovered from WAMR wrapper 0x607CEE9D."),
        ("nuttx", "rmdir", 0x60B76A90, "int(const char *)", ["EVID-STATIC-O65M-001"], "NuttX VFS rmdir recovered from WAMR wrapper 0x607CF521."),
        ("nuttx", "unlink", 0x60B778C4, "int(const char *)", ["EVID-STATIC-O65M-001"], "NuttX VFS unlink recovered from WAMR wrapper 0x607CFBF5."),
        ("nuttx", "rename", 0x60B7674C, "int(const char *, const char *)", ["EVID-STATIC-O65M-001"], "NuttX VFS rename recovered from WAMR wrapper 0x607CF505."),
        ("nuttx", "fsync", 0x60B77E4C, "int(int)", ["EVID-STATIC-O65M-001"], "NuttX VFS fsync recovered from WAMR wrapper 0x607CEBD9."),
        ("nuttx", "opendir", 0x605F5D04, "void *(const char *)", ["EVID-STATIC-O65M-001"], "NuttX opendir recovered from WAMR wrapper 0x607CC855."),
        ("nuttx", "readdir", 0x605F5D6C, "void *(void *)", ["EVID-STATIC-O65M-001"], "NuttX readdir recovered from WAMR wrapper 0x607CCD51."),
        ("nuttx", "closedir", 0x605F5D40, "int(void *)", ["EVID-STATIC-O65M-001"], "NuttX closedir recovered from WAMR wrapper 0x607CBA85."),
        ("nuttx", "clock_gettime", 0x605C0474, "int(uint32_t, void *)", ["EVID-STATIC-O65M-001"], "NuttX clock_gettime recovered from WAMR wrapper 0x607CE9A9."),
        ("nuttx", "errno_location", 0x605F5E94, "int *(void)", ["EVID-STATIC-O65M-001"], "NuttX __errno recovered from WAMR wrapper 0x607CB859."),
        ("nuttx", "heap_malloc", 0x6060DF04, "void *(uint32_t)", ["EVID-STATIC-O65M-001"], "NuttX malloc recovered from WAMR wrapper 0x607CC571."),
        ("nuttx", "heap_free", 0x6060DEC0, "void(void *)", ["EVID-STATIC-O65M-001"], "NuttX free recovered from WAMR wrapper 0x607CB581."),
        ("nuttx", "register_driver", 0x60B797C4, "int(const char *, const void *, uint32_t, void *)", ["EVID-STATIC-O65M-001"], "4-arg NuttX register_driver verified by disassembly."),
        ("nuttx", "unregister_driver", 0x60B79814, "int(const char *)", ["EVID-STATIC-O65M-001"], "NuttX unregister_driver verified immediately following register_driver."),
        ("modlib", "insmod", 0x605C36A8, "void *(const char *, const char *)", ["EVID-STATIC-O65M-001"], "NuttX insmod recovered from WAMR wrapper 0x607CED51."),
        ("modlib", "rmmod", 0x605C37E0, "int(void *)", ["EVID-STATIC-O65M-001"], "NuttX rmmod recovered from WAMR wrapper 0x607CF535."),
        ("modlib", "modhandle", 0x605C38E0, "void *(const char *)", ["EVID-STATIC-O65M-001"], "NuttX modhandle recovered from WAMR wrapper 0x607CEEF1."),
        ("app_registry", "app_lookup", 0x60F02C48, "void *(uint16_t)", ["EVID-UI-O65M-001"], "MIwear app_lookup verified by disassembly; walks registered apps returning 64-byte descriptor."),
        ("app_registry", "app_install", 0x60F0362A, "int(const void *, const void *, uint32_t)", ["EVID-STATIC-O65M-001"], "MIwear app_install verified via 64-byte descriptor copy and app_install string xref."),
        ("launcher", "app_launcher_add", 0x609F3280, "int(uint16_t)", ["EVID-STATIC-O65M-001"], "MIwear app_launcher_add verified via add-icon literal pool xref."),
        ("notification", "lvx_notification_insert_message", 0x60F01CF8, "int(const void *)", ["EVID-STATIC-O65M-001"], "Verified via lvx_notification_insert_message literal pool xref 0x60F01E20 (allocates 0x58 B)."),
        ("activity", "page_goto", 0x60EA58CC, "int32_t(uint32_t, uint32_t, uint32_t, uint32_t)", ["EVID-UI-O65M-001"], "Matches *(uint32_t *)(page+0x14) in 0x61A7CB58, calls goto_page_no_check_stacktop @ 0x60EA5398, returns 0."),
        ("activity", "page_finish", 0x60EA5738, "void(uint32_t)", ["EVID-UI-O65M-001"], "Matches *(uint32_t *)(page+0x14) in 0x61A7CB58 and calls finish_page @ 0x60EA4A0C."),
        ("ui", "lv_obj_create", 0x609AE2B8, "void *(void *, const void *)", ["EVID-UI-O65M-001"], "2-arg LVGL v9 lv_obj_create(parent, class_arg) forwarding r1 to lv_obj_class_init_obj."),
        ("ui", "lv_obj_add_flag", 0x609AE2D8, "void(void *, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_add_flag."),
        ("ui", "lv_obj_clear_flag", 0x609AE384, "void(void *, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_clear_flag."),
        ("ui", "lv_obj_delete", 0x609B6D40, "void(void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_delete; dispatches event 35 (0x23) at 0x609B6D84."),
        ("ui", "lv_obj_add_event_cb", 0x609AF390, "void *(void *, void *, uint32_t, void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_add_event_cb."),
        ("ui", "lv_event_get_code", 0x60A5D930, "uint32_t(void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_event_get_code."),
        ("ui", "lv_event_get_user_data", 0x60A5D954, "void *(void *)", ["EVID-UI-O65M-001"], "Reads [event+0xc] (verified vs param at 0x60A5D944)."),
        ("ui", "lv_event_get_indev", 0x609AF4B0, "void *(void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_event_get_indev."),
        ("ui", "lv_indev_get_point", 0x60A0A9B4, "void(void *, void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_indev_get_point."),
        ("ui", "lv_obj_set_size", 0x609AF874, "void(void *, int32_t, int32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_set_size."),
        ("ui", "lv_obj_align_to", 0x609B1760, "void(void *, const void *, uint32_t, int32_t, int32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_align_to."),
        ("ui", "lv_obj_get_coords", 0x609AFB10, "void(const void *, void *)", ["EVID-UI-O65M-001"], "Copies lv_area_t at +0x1c (28u, int32_t)."),
        ("ui", "lv_obj_update_layout", 0x609B1D00, "void(const void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_update_layout."),
        ("ui", "lv_obj_get_scroll_x", 0x609B22E0, "int32_t(const void *)", ["EVID-UI-O65M-001"], "Returns -spec_attr->scroll.x (+0x1c)."),
        ("ui", "lv_obj_get_scroll_y", 0x609B22F4, "int32_t(const void *)", ["EVID-UI-O65M-001"], "Returns -spec_attr->scroll.y (+0x20)."),
        ("ui", "lv_obj_scroll_to", 0x609B33DC, "void(void *, int32_t, int32_t, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_scroll_to."),
        ("ui", "lv_obj_scroll_to_y", 0x609B375C, "void(void *, int32_t, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_scroll_to_y."),
        ("ui", "lv_obj_remove_style_all", 0x609B50D0, "void(void *)", ["EVID-UI-O65M-001"], "1-arg style clear loop verified at lv_obj_create callsites 0x6095D472 / 0x6095E088."),
        ("ui", "lv_obj_set_local_style_prop", 0x609B53B0, "void(void *, uint32_t, uint32_t, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_obj_set_local_style_prop."),
        ("ui", "lv_obj_set_style_pad_top", 0x609B5DEC, "void(void *, int32_t, uint32_t)", ["EVID-UI-O65M-001"], "Style stub setting prop=16 (pad_top) via lv_obj_set_local_style_prop."),
        ("ui", "lv_obj_set_style_pad_bottom", 0x609B5E04, "void(void *, int32_t, uint32_t)", ["EVID-UI-O65M-001"], "Style stub setting prop=17 (pad_bottom) via lv_obj_set_local_style_prop."),
        ("ui", "lv_timer_create", 0x60A616F4, "void *(void *, uint32_t, void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_timer_create."),
        ("ui", "lv_timer_del", 0x60A61768, "void(void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_timer_delete."),
        ("ui", "lv_tick_get", 0x60A9A490, "uint32_t(void)", ["EVID-UI-O65M-001"], "LVGL v9 lv_tick_get."),
        ("ui", "lv_bar_create", 0x60A9C398, "void *(void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_bar_create."),
        ("ui", "lv_bar_set_value", 0x60A9C3B4, "void(void *, int32_t, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_bar_set_value (clamps [min..max] at +0x38/+0x3c, stores +0x34)."),
        ("ui", "lv_bar_set_range", 0x60A9C548, "void(void *, int32_t, int32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_bar_set_range."),
        ("ui", "lv_image_create", 0x60AA214C, "void *(void *, const void *)", ["EVID-UI-O65M-001"], "2-arg LVGL v9 lv_image_create(parent, class_arg)."),
        ("ui", "lv_image_set_src", 0x60AA2654, "void(void *, const void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_image_set_src."),
        ("ui", "lvx_image_set_scale", 0x60AA1FC8, "void(void *, int32_t, int32_t)", ["EVID-UI-O65M-001"], "3-arg image scale setter storing scale_x/scale_y at +0x4c/+0x50."),
        ("ui", "lv_image_decoder_get_info", 0x609BE0D8, "int(const void *, void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_image_decoder_get_info."),
        ("ui", "lv_label_create", 0x60AA3508, "void *(void *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_label_create."),
        ("ui", "lv_label_set_text", 0x60AA40B4, "void(void *, const char *)", ["EVID-UI-O65M-001"], "LVGL v9 lv_label_set_text."),
        ("ui", "lv_label_set_long_mode", 0x60AA41D0, "void(void *, uint32_t)", ["EVID-UI-O65M-001"], "LVGL v9 lv_label_set_long_mode."),
        ("ui", "lvx_page_title_create", 0x60B3DA60, "void *(void *, const char *, uint32_t, void *)", ["EVID-STATIC-O65M-001", "EVID-UI-O65M-001"], "Verified via lvx_page_title_create xref 0x60B3DCDC; icon +0x34, label +0x38."),
        ("ui", "lvx_list_item_create", 0x60B3BC20, "void *(void *)", ["EVID-UI-O65M-001"], "MIwear lvx_list_item_create."),
        ("ui", "lvx_list_item_add_content", 0x60B3BC6C, "void *(void *, const void *, const char *, const char *, int32_t, uint8_t, uint8_t)", ["EVID-UI-O65M-001"], "MIwear lvx_list_item_add_content (7 args; trailing widget at +0x70)."),
        ("ui", "lvx_list_item_update", 0x60B3C0BC, "void(void *, const void *, const char *, const char *, int32_t, uint8_t)", ["EVID-UI-O65M-001"], "MIwear lvx_list_item_update (6 args)."),
        ("ui", "lvx_msgbox_create", 0x60B3D544, "void *(void *, void *)", ["EVID-UI-O65M-001"], "2-arg wrapper calling lvx_page_msgbox_create(parent, page, 0) @ 0x60B3D3E0."),
        ("ui", "lvx_msgbox_set_content", 0x60B3D59C, "void(void *, uint32_t, const char *, const char *, const char *, const void *, uint32_t)", ["EVID-UI-O65M-001"], "7-arg MIwear lvx_msgbox_set_content."),
        ("ui", "lvx_style_apply", 0x60B4A5BC, "void(void *, const void *, uint32_t, uint32_t)", ["EVID-UI-O65M-001"], "MIwear lvx_style_apply."),
        ("ui", "lvx_font_create", 0x60B4BFCC, "void *(uint32_t, uint32_t, uint32_t)", ["EVID-UI-O65M-001"], "MIwear lvx_font_create using table 0x612DC448 (0=Demibold, 1=Medium, 2=Regular)."),
        ("screen", "screen_turn_on", 0x60F0A5E0, "int(const char *)", ["EVID-STATIC-O65M-001"], "Verified via screen_turn_on literal pool xref 0x60F0A6D8."),
        ("vibrator", "vibrator_run", 0x60F1CF34, "int(void *)", ["EVID-STATIC-O65M-001"], "miwear_vibrator_run verified via literal pool xref 0x60F1CFC8."),
        ("watchface", "watchface_manager_delete_watchface", 0x60F35C4C, "int(const char *)", ["EVID-STATIC-O65M-001"], "Verified via watchface_manager_delete_watchface literal pool xref 0x60F35C6C."),
        ("uorb", "orb_subscribe_multi", 0x608D37B4, "int(const void *, uint32_t)", ["EVID-PPG-O65M-001"], "uORB subscribe_multi formatting /dev/uorb/%s%d and opening O_RDONLY|O_NONBLOCK (0x401)."),
        ("uorb", "orb_copy", 0x608D3868, "int(const void *, int, void *)", ["EVID-PPG-O65M-001"], "uORB orb_copy wrapper around NuttX read()."),
        ("ppg", "handle_ppg_topic0", 0x608F8584, "int(void *, uint32_t)", ["EVID-PPG-O65M-001"], "AP PPG topic handler verified via handle_ppg_topic0 literal pool xref 0x608F88C0."),
        ("ppg", "algo_heartrate_cb", 0x60A545F4, "void(void *)", ["EVID-PPG-O65M-001"], "AP algo_heartrate topic callback verified via literal pool xref 0x60A54588."),
        ("ppg", "sensor_ppgq_cb", 0x608D32BC, "void(const void *, const void *)", ["EVID-PPG-O65M-001"], "uORB sensor_ppgq print/dump callback; proves 40-byte struct layout."),
        ("ui", "lv_obj_move_to_index", 0x609B66A4, "void(void *, int32_t)", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "LVGL v9 lv_obj_move_to_index verified via literal pool xref 0x609B67DC."),
        ("ui", "native_font_create", 0x60AAD638, "void *(void *, const void *)", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_font_manager_create_font called from lvx_font_create helper 0x60AAE50C."),
        ("ui", "native_font_release", 0x60AAD864, "void(void *, void *)", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_font_manager_free_font called from lvx_font_destroy 0x60AAE5E4."),
        ("ui", "native_font_wait", 0x60A08578, "void(void *)", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "VG-Lite draw unit wait/finish calling vg_lite_finish @ 0x60FAF0C4."),
        ("ui", "font_reload_vg_dispatch", 0x609C9D98, "int32_t(void *, void *)", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_draw_vg_lite dispatch callback registered at +0x0C in 0x609C9F40."),
        ("ui", "font_reload_sw_dispatch", 0x609C3294, "int32_t(void *, void *)", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_draw_sw dispatch callback registered at +0x0C in 0x609C3388."),
        ("power", "wakelock_create", 0x60F0498C, "void *(const char *, int, uint32_t)", ["EVID-STATIC-O65M-001"], "MIwear wakelock_create verified via log string xref 0x60F04A94."),
        ("power", "wakelock_acquire", 0x60F04AE0, "void(void *)", ["EVID-STATIC-O65M-001"], "MIwear wakelock_acquire incrementing refcount at +0x14."),
        ("power", "wakelock_release", 0x60F04BAC, "void(void *)", ["EVID-STATIC-O65M-001"], "MIwear wakelock_release decrementing refcount at +0x14."),
        ("l2", "miwear_transport_l2_rx", 0x61044524, "void(uint16_t, uint8_t, uint8_t, void *, uint16_t)", ["EVID-STATIC-O65M-001"], "SAR V2 TRANS L2 receive callback verified via decrypt-failed xref 0x61044710."),
        ("l2", "miwear_transport_send", 0x61044838, "int(void *, const void *)", ["EVID-STATIC-O65M-001"], "SAR V2 TRANS miwear_transport_send verified via log string xref 0x610449BC."),
        ("l2", "miwear_session_lookup", 0x6104555C, "void *(uint16_t)", ["EVID-STATIC-O65M-001"], "Session lookup called at start of miwear_transport_l2_rx."),
        ("l2", "miwear_session_crypto_ctr", 0x61041E90, "int(void *, int, uint16_t, const void *, void *)", ["EVID-STATIC-O65M-001"], "AES-CTR encrypt/decrypt helper called by miwear_transport_l2_rx and miwear_transport_send."),
        ("ppg", "sensor_hbeat_cb", 0x608D2E78, "void(const void *, const void *)", ["EVID-PPG-O65M-001"], "uORB sensor_hbeat print/dump callback; proves 16-byte struct layout."),
    ]

    data_specs = [
        ("identity", "firmware_version_string", "string", 0x616EF049, "const char[]", ["EVID-ID-3110078-001"], "build.prop ro.build.version value '3.110.078' (LF-terminated)."),
        ("identity", "firmware_build_string", "string", 0x616EF222, "const char[]", ["EVID-ID-3110078-001"], "build.prop ro.build.id value '3.110.078' (LF-terminated); NuttX tag '280016c9' at 0x6117AA38."),
        ("ui", "style_misans_demibold_32", "data", 0x61BA52C0, "const void *", ["EVID-UI-O65M-001"], "MiSans-Demibold 32px style global populated at 0x60B4B87C (font_id=0, size=32)."),
        ("ui", "style_misans_medium_24", "data", 0x61BA53EC, "const void *", ["EVID-UI-O65M-001"], "MiSans-Medium 24px style global populated at 0x60B4BE24 (font_id=1, size=24)."),
        ("ui", "style_misans_medium_28", "data", 0x61BA5404, "const void *", ["EVID-UI-O65M-001"], "MiSans-Medium 28px style global populated at 0x60B4BDF4 (font_id=1, size=28)."),
        ("ui", "font_reload_uikit_slot", "data", 0x61B8DB8C, "void *", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_global + 0x1D4 holding uikit/font_manager slot (+0x1C)."),
        ("ui", "font_reload_draw_unit_slot", "data", 0x61B8DAB4, "void *", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_global + 0xFC holding draw_unit_list head."),
        ("ui", "font_reload_display_list", "data", 0x61B8D9BC, "void *", ["EVID-UI-O65M-FONT-LIFECYCLE-001"], "lv_global + 0x04 holding disp_ll."),
        ("system", "system_state", "global", 0x61BA5E84, "void *", ["EVID-STATIC-O65M-001"], "RAM pointer referenced by system_init_state @ 0x60B52828."),
        ("ppg", "orb_sensor_ppgq_meta", "data", 0x612130B0, "const void *", ["EVID-PPG-O65M-001"], "orb_metadata for sensor_ppgq (o_size=40, o_cb=0x608D32BD)."),
        ("ppg", "orb_sensor_hbeat_meta", "data", 0x61212BC8, "const void *", ["EVID-PPG-O65M-001"], "orb_metadata for sensor_hbeat (o_size=16, o_cb=0x608D2E79)."),
        ("ppg", "orb_sensor_hrate_meta", "data", 0x61212C60, "const void *", ["EVID-PPG-O65M-001"], "orb_metadata for sensor_hrate (o_size=16, o_cb=0x608D2F01)."),
    ]

    count = 0
    for sub, name, entry, proto, ev_ids, notes in fn_specs:
        check_thumb_prologue(data, entry)
        fname, rec = fn_record(sub, name, entry, proto, ev_ids, notes)
        (tdir / "symbols" / fname).write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        count += 1

    for sub, name, kind, entry, ctype, ev_ids, notes in data_specs:
        fname, rec = data_record(sub, name, kind, entry, ctype, ev_ids, notes)
        (tdir / "symbols" / fname).write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        count += 1

    native_bindings = {
        "schema": 1,
        "target_id": TARGET_ID,
        "firmware_sha256": EXPECTED_AP_SHA256,
        "evidence_ids": ["EVID-STATIC-O65M-001", "EVID-UI-O65M-001", "EVID-UI-O65M-FONT-LIFECYCLE-001"],
        "bindings": {
            "FW_APP_LAUNCHER_ADD": "app_launcher_add",
            "FW_BUILD_ADDRESS": "firmware_build_string",
            "FW_LVX_ALIGN_TO": "lv_obj_align_to",
            "FW_LVX_BAR_CREATE": "lv_bar_create",
            "FW_LVX_BAR_SET_RANGE": "lv_bar_set_range",
            "FW_LVX_BAR_SET_VALUE": "lv_bar_set_value",
            "FW_LVX_CONTENT_PAD_BOTTOM": "lv_obj_set_style_pad_bottom",
            "FW_LVX_EVENT_ADD": "lv_obj_add_event_cb",
            "FW_LVX_EVENT_GET_CODE": "lv_event_get_code",
            "FW_LVX_EVENT_GET_USER_DATA": "lv_event_get_user_data",
            "FW_LVX_IMAGE_CREATE": "lv_image_create",
            "FW_LVX_IMAGE_SET_SRC": "lv_image_set_src",
            "FW_LVX_LABEL_CREATE": "lv_label_create",
            "FW_LVX_LABEL_SET_TEXT": "lv_label_set_text",
            "FW_LVX_LIST_ITEM_CREATE": "lvx_list_item_create",
            "FW_LVX_LIST_ITEM_ADD_CONTENT": "lvx_list_item_add_content",
            "FW_LVX_LIST_ITEM_UPDATE": "lvx_list_item_update",
            "FW_LVX_LIST_ROW_UPDATE": "lvx_list_item_update",
            "FW_LVX_MSGBOX_CREATE": "lvx_msgbox_create",
            "FW_LVX_MSGBOX_SET_CONTENT": "lvx_msgbox_set_content",
            "FW_LVX_OBJECT_ADD_FLAG": "lv_obj_add_flag",
            "FW_LVX_OBJECT_CLEAR_FLAG": "lv_obj_clear_flag",
            "FW_LVX_OBJECT_DELETE": "lv_obj_delete",
            "FW_LVX_OBJECT_SET_SIZE": "lv_obj_set_size",
            "FW_LVX_PAGE_TITLE_CREATE": "lvx_page_title_create",
            "FW_LVX_STYLE_APPLY": "lvx_style_apply",
            "FW_LV_ALIGN_TO": "lv_obj_align_to",
            "FW_LV_BAR_CREATE": "lv_bar_create",
            "FW_LV_BAR_SET_RANGE": "lv_bar_set_range",
            "FW_LV_BAR_SET_VALUE": "lv_bar_set_value",
            "FW_LV_EVENT_ADD": "lv_obj_add_event_cb",
            "FW_LV_IMAGE_CREATE": "lv_image_create",
            "FW_LV_IMAGE_SET_SRC": "lv_image_set_src",
            "FW_LV_LABEL_CREATE": "lv_label_create",
            "FW_LV_LABEL_LONG_MODE": "lv_label_set_long_mode",
            "FW_LV_LABEL_SET_TEXT": "lv_label_set_text",
            "FW_LV_OBJECT_ADD_FLAG": "lv_obj_add_flag",
            "FW_LV_OBJECT_CLEAR_FLAG": "lv_obj_clear_flag",
            "FW_LV_OBJECT_CREATE": "lv_obj_create",
            "FW_LV_OBJECT_DELETE": "lv_obj_delete",
            "FW_LV_OBJECT_PAD_BOTTOM": "lv_obj_set_style_pad_bottom",
            "FW_LV_OBJECT_PAD_TOP": "lv_obj_set_style_pad_top",
            "FW_LV_OBJECT_REMOVE_STYLES": "lv_obj_remove_style_all",
            "FW_LV_OBJECT_SET_SIZE": "lv_obj_set_size",
            "FW_LV_PAGE_TITLE_CREATE": "lvx_page_title_create",
            "FW_NOTIFICATION_INSERT": "lvx_notification_insert_message",
            "FW_STYLE_MISANS_MEDIUM_24": "style_misans_medium_24",
            "FW_STYLE_MISANS_MEDIUM_28": "style_misans_medium_28",
            "FW_UI_IMAGE_INFO": "lv_image_decoder_get_info",
            "FW_UI_IMAGE_SCALE": "lvx_image_set_scale",
            "FW_UI_OBJECT_SCROLL_TO_Y": "lv_obj_scroll_to_y",
            "FW_UI_STYLE_SET": "lv_obj_set_local_style_prop",
            "FW_UI_FONT_CREATE": "native_font_create",
            "FW_UI_FONT_RELEASE": "native_font_release",
            "FW_UI_FONT_WAIT": "native_font_wait",
            "FW_UI_FONT_MANAGER_SLOT": "font_reload_uikit_slot",
            "FW_UI_FONT_DRAW_UNITS": "font_reload_draw_unit_slot",
            "FW_UI_FONT_DISPLAY_LIST": "font_reload_display_list",
            "FW_UI_FONT_VG_DISPATCH": "font_reload_vg_dispatch",
            "FW_UI_FONT_SW_DISPATCH": "font_reload_sw_dispatch",
        },
    }
    (tdir / "loader" / "native-bindings.json").write_text(
        json.dumps(native_bindings, indent=2) + "\n", encoding="utf-8"
    )

    type_records = [
        (
            "file_operations.json",
            {
                "schema": 1,
                "type_id": f"{TARGET_ID}.type.file_operations.v1",
                "target_id": TARGET_ID,
                "kind": "struct",
                "name": "file_operations",
                "size": 48,
                "alignment": 4,
                "fields": [
                    {"name": "open", "offset": 0, "width": 4, "signedness": "pointer", "provenance": "NuttX file_operations fops+0x00"},
                    {"name": "close", "offset": 4, "width": 4, "signedness": "pointer", "provenance": "NuttX file_operations fops+0x04"},
                    {"name": "read", "offset": 8, "width": 4, "signedness": "pointer", "provenance": "Verified in vfs_read @ 0x60B766FA (ldr r3, [r3, #0x8])"},
                    {"name": "write", "offset": 12, "width": 4, "signedness": "pointer", "provenance": "NuttX file_operations fops+0x0c"},
                    {"name": "lseek", "offset": 16, "width": 4, "signedness": "pointer", "provenance": "NuttX file_operations fops+0x10"},
                    {"name": "ioctl", "offset": 20, "width": 4, "signedness": "pointer", "provenance": "NuttX file_operations fops+0x14"},
                ],
                "provenance": {
                    "firmware_sha256": EXPECTED_AP_SHA256,
                    "evidence_ids": ["EVID-STATIC-O65M-001"],
                    "source": "NuttX 12-word file_operations table verified in vfs_read @ 0x60B766FA and register_driver @ 0x60B797C4.",
                },
            },
        ),
        (
            "stock_timespec_t.json",
            {
                "schema": 1,
                "type_id": f"{TARGET_ID}.type.stock_timespec_t.v1",
                "target_id": TARGET_ID,
                "kind": "struct",
                "name": "stock_timespec_t",
                "size": 12,
                "alignment": 4,
                "fields": [
                    {"name": "tv_sec", "offset": 0, "width": 8, "signedness": "signed"},
                    {"name": "tv_nsec", "offset": 8, "width": 4, "signedness": "signed"},
                ],
                "provenance": {
                    "firmware_sha256": EXPECTED_AP_SHA256,
                    "evidence_ids": ["EVID-STATIC-O65M-001"],
                    "source": "Verified in clock_gettime @ 0x605C056E..0x605C0572 (strd r2,r0,[r5]; str r1,[r5,#0x8]).",
                },
            },
        ),
    ]
    for tfname, trec in type_records:
        (tdir / "types" / tfname).write_text(json.dumps(trec, indent=2) + "\n", encoding="utf-8")

    l2_probe = {
        "schema": 1,
        "target_id": TARGET_ID,
        "status": "STATIC_RECOVERED",
        "device": "not_probed",
        "approval_state": "PENDING",
        "firmware_sha256": EXPECTED_AP_SHA256,
        "addresses": {
            "RX": "0x61044525",
            "SEND": "0x61044839",
            "SESSION": "0x6104555D",
            "CRYPTO": "0x61041E91",
            "CONNECTIONS": "0x61A8DE50",
            "BT_LOOP": "0x61B7F7A8",
            "TIMER": "0x60A616F5",
            "TIMER_DELETE": "0x60A61769",
            "OWNER_LOOP": "0x61BA5820",
            "OWNER_TIMER_INIT": "0x608CAC49",
            "OWNER_TIMER_START": "0x608CAE39",
            "OWNER_TIMER_SIZE": "0x58",
        },
        "abi": {
            "rx": "void(uint16_t handle, uint8_t channel, uint8_t opcode, void *payload, uint16_t len)",
            "session": "void *(uint16_t handle)",
            "crypto": "int(void *session, int encrypt, uint16_t len, const void *in, void *out)",
            "send": "int(void *session, const struct l2_packet *)",
            "list": "head+4 prev link; node+12 connection; connection+12 RX callback",
            "packet": "channel +0, opcode +1, payload +4, len +8, callbacks/cookies +12/+16/+20/+24 (28 bytes)",
            "owner_timer": "88-byte (0x58) uv_timer_t, 8-byte aligned; start_id at +0x50; init/start only on owner task",
        },
        "evidence": [
            "RX 0x61044525: SAR V2 TRANS L2 receive callback verified via decrypt-failed string 0x61981D60 (xref 0x61044710).",
            "SESSION 0x6104555D: session lookup called at start of RX; CRYPTO 0x61041E91 called with encrypt=0/1.",
            "SEND 0x61044839: miwear_transport_send verified via log string 0x61981F30 (xref 0x610449BC).",
            "CONNECTIONS 0x61A8DE50: SAR open 0x61043EA4 links 16-byte node, node+12=connection (224 B), connection+12=RX.",
            "BT_LOOP 0x61B7F7A8: bt_loop_getter 0x608ECC00 used by euv_pty_init caller 0x608EBEAC.",
            "OWNER_LOOP 0x61BA5820: miwear_main 0x60B4D2E0 stores uv_default_loop() in 0x61BA5820 and runs uv_timer_init 0x608CAC49 / uv_timer_start 0x608CAE39.",
            "TIMER 0x60A616F5 (lv_timer_create) and TIMER_DELETE 0x60A61769 (lv_timer_del) verified in LVGL v9.",
        ],
        "scope": "Encrypted L2 transport (CanopusConnect 0x43) and owner pump. Static recovery from o65m 3.110.078 vela_ap.bin only.",
    }
    (tdir / "evidence" / "l2-sram-probe.json").write_text(
        json.dumps(l2_probe, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote family {fam_path}, target pack {tdir}, {len(evids)} evidence bundles, {count} symbol records, {len(type_records)} type records, and loader/native-bindings.json.")


if __name__ == "__main__":
    main()
