#!/usr/bin/env python3
"""Unit tests for --fix-wamr-multi-instance patch in patch_o65m_3110078.py."""
from __future__ import annotations

import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_o65m_3110078 as p

VELA_AP_CANDIDATES = [
    os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "work", "unpacked", "vela_ap.bin")
    ),
    "/tmp/fw_ap/vela_ap.bin",
]
VELA_AP_PATH = next((c for c in VELA_AP_CANDIDATES if os.path.isfile(c)), "")


class TestWamrMultiInstancePatch(unittest.TestCase):
    def test_cli_flag_enabled_by_all_and_standalone(self):
        args_all = p.parse_args(["in.zip", "--all", "--dry-run"])
        self.assertTrue(args_all.fix_wamr_multi_instance)

        args_only = p.parse_args(["in.zip", "--fix-wamr-multi-instance", "--dry-run"])
        self.assertTrue(args_only.fix_wamr_multi_instance)
        self.assertFalse(args_only.enable_canopus)

        args_canopus = p.parse_args(["in.zip", "--enable-canopus", "--dry-run"])
        self.assertFalse(args_canopus.fix_wamr_multi_instance)

    def test_constants_exact_offsets_and_trampoline_layout(self):
        self.assertEqual(p.WAMR_INIT_WRAP_OFF, 0x607D1898 - p.BASE_ADDR)
        self.assertEqual(p.WAMR_DESTROY_OFF, 0x607E2750 - p.BASE_ADDR)
        self.assertEqual(len(p.WAMR_INIT_WRAP_EXPECT), 4)
        self.assertEqual(len(p.WAMR_INIT_WRAP_NEW), 4)
        self.assertEqual(len(p.WAMR_DESTROY_EXPECT), 28)
        self.assertEqual(len(p.WAMR_DESTROY_NEW), 28)
        # First instruction of wasm_runtime_destroy must be `bx lr` (0x4770)
        self.assertEqual(p.WAMR_DESTROY_NEW[:2], b"\x70\x47")
        # Trailing literal word must be &mem_alloc_type (0x61b7e8f4)
        lit = struct.unpack_from("<I", p.WAMR_DESTROY_NEW, 24)[0]
        self.assertEqual(lit, 0x61B7E8F4)

    @unittest.skipUnless(bool(VELA_AP_PATH), "unpacked vela_ap.bin not present")
    def test_apply_fix_wamr_on_real_vela_ap(self):
        with open(VELA_AP_PATH, "rb") as f:
            stock = f.read()

        args = p.parse_args(["in.zip", "--fix-wamr-multi-instance", "--dry-run"])
        patched, notes = p.apply_patches(stock, args)

        self.assertEqual(len(patched), len(stock))
        self.assertEqual(len(notes), 2)
        self.assertEqual(
            bytes(patched[p.WAMR_INIT_WRAP_OFF : p.WAMR_INIT_WRAP_OFF + 4]),
            p.WAMR_INIT_WRAP_NEW,
        )
        self.assertEqual(
            bytes(patched[p.WAMR_DESTROY_OFF : p.WAMR_DESTROY_OFF + 28]),
            p.WAMR_DESTROY_NEW,
        )

        # Ensure no bytes outside the two patch windows were modified
        allowed = set(range(p.WAMR_INIT_WRAP_OFF, p.WAMR_INIT_WRAP_OFF + 4)) | set(
            range(p.WAMR_DESTROY_OFF, p.WAMR_DESTROY_OFF + 28)
        )
        diffs = {i for i in range(len(stock)) if stock[i] != patched[i]}
        self.assertTrue(diffs.issubset(allowed))
        self.assertGreater(len(diffs), 0)


if __name__ == "__main__":
    unittest.main()
