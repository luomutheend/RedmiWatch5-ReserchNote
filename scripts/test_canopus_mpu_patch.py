#!/usr/bin/env python3
"""Unit tests for --enable-canopus MPU Region 1 XN+PXN patch in patch_o65m_3110078.py."""
from __future__ import annotations

import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_o65m_3110078 as p

VELA_AP_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "work", "unpacked", "vela_ap.bin")
)


class TestCanopusMpuPatch(unittest.TestCase):
    def test_cli_flag_default_off_even_with_all(self):
        args_all = p.parse_args(["in.zip", "--all", "--dry-run"])
        self.assertFalse(args_all.enable_canopus)

        args_canopus = p.parse_args(["in.zip", "--enable-canopus", "--dry-run"])
        self.assertTrue(args_canopus.enable_canopus)

    def test_constants_exact_offsets_and_bytes(self):
        self.assertEqual(p.CANOPUS_MPU_R1_RBAR_OFF, 0x60F5E30C - p.BASE_ADDR)
        self.assertEqual(p.CANOPUS_MPU_R1_RLAR_OFF, 0x60F5E430 - p.BASE_ADDR)
        self.assertEqual(p.CANOPUS_MPU_R1_RBAR_EXPECT, bytes.fromhex("43 f0 03 03"))
        self.assertEqual(p.CANOPUS_MPU_R1_RBAR_NEW, bytes.fromhex("43 f0 02 03"))
        self.assertEqual(p.CANOPUS_MPU_R1_RLAR_EXPECT, struct.pack("<I", 0x63D73FF9))
        self.assertEqual(p.CANOPUS_MPU_R1_RLAR_NEW, struct.pack("<I", 0x63D73FE9))

    @unittest.skipUnless(os.path.isfile(VELA_AP_PATH), "unpacked vela_ap.bin not present")
    def test_apply_enable_canopus_on_real_vela_ap(self):
        with open(VELA_AP_PATH, "rb") as f:
            stock = f.read()

        args = p.parse_args(["in.zip", "--enable-canopus", "--dry-run"])
        patched, notes = p.apply_patches(stock, args)

        self.assertEqual(len(patched), len(stock))
        self.assertEqual(len(notes), 2)

        diffs = [i for i in range(len(stock)) if stock[i] != patched[i]]
        self.assertEqual(diffs, [0x99E30E, 0x99E430])
        self.assertEqual(stock[0x99E30E], 0x03)
        self.assertEqual(patched[0x99E30E], 0x02)
        self.assertEqual(stock[0x99E430], 0xF9)
        self.assertEqual(patched[0x99E430], 0xE9)

        # Verify patched RLAR has PXN=0 (bit 4) while preserving LIMIT, AttrIndx=4, EN=1
        rlar = struct.unpack_from("<I", patched, p.CANOPUS_MPU_R1_RLAR_OFF)[0]
        self.assertEqual(rlar, 0x63D73FE9)
        self.assertEqual(rlar & (1 << 4), 0)
        self.assertEqual(rlar & 0x0F, 0x09)


if __name__ == "__main__":
    unittest.main()
