#!/usr/bin/env python3
"""Unit tests for --fix-gnss-altitude and --fix-gnss-epo patches in patch_o65m_3110078.py."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_o65m_3110078 as p

VELA_AP_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "work", "unpacked", "vela_ap.bin")
)
VELA_SENSOR_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "work", "unpacked", "vela_sensor.bin")
)


class TestGnssPatches(unittest.TestCase):
    def test_cli_flags_default_off_even_with_all(self):
        args_all = p.parse_args(["in.zip", "--all", "--dry-run"])
        self.assertFalse(args_all.fix_gnss_altitude)
        self.assertFalse(args_all.fix_gnss_epo)

        args_gnss = p.parse_args(
            ["in.zip", "--fix-gnss-altitude", "--fix-gnss-epo", "--dry-run"]
        )
        self.assertTrue(args_gnss.fix_gnss_altitude)
        self.assertTrue(args_gnss.fix_gnss_epo)

    def test_constants_exact_offsets_and_bytes(self):
        self.assertEqual(p.GNSS_ALT_LOCK_OFF, 0x60D69AE0 - p.BASE_ADDR)
        self.assertEqual(p.GNSS_ALT_LOCK_EXPECT, bytes.fromhex("69 d5 95 ed 06 0a"))
        self.assertEqual(p.GNSS_ALT_LOCK_NEW, bytes.fromhex("00 bf"))

        self.assertEqual(p.GNSS_ALT_ZERO_OFF, 0x60D699E2 - p.BASE_ADDR)
        self.assertEqual(p.GNSS_ALT_ZERO_EXPECT, bytes.fromhex("c0 f2 c4 80"))
        self.assertEqual(p.GNSS_ALT_ZERO_NEW, bytes.fromhex("00 bf 00 bf"))

        self.assertEqual(p.GNSS_SPD_ZERO_OFF, 0x60D69A56 - p.BASE_ADDR)
        self.assertEqual(p.GNSS_SPD_ZERO_EXPECT, bytes.fromhex("c0 f2 8a 80"))
        self.assertEqual(p.GNSS_SPD_ZERO_NEW, bytes.fromhex("00 bf 00 bf"))

        self.assertEqual(p.GNSS_HACC_ZERO_OFF, 0x60D69A78 - p.BASE_ADDR)
        self.assertEqual(p.GNSS_HACC_ZERO_EXPECT, bytes.fromhex("79 db"))
        self.assertEqual(p.GNSS_HACC_ZERO_NEW, bytes.fromhex("00 bf"))

        self.assertEqual(p.GNSS_VACC_ZERO_OFF, 0x60D69A94 - p.BASE_ADDR)
        self.assertEqual(p.GNSS_VACC_ZERO_EXPECT, bytes.fromhex("6b db"))
        self.assertEqual(p.GNSS_VACC_ZERO_NEW, bytes.fromhex("00 bf"))

        self.assertEqual(p.GNSS_EPO_FALLBACK_OFF, 0x0001D402 - p.SENSOR_BASE_ADDR)
        self.assertEqual(p.GNSS_EPO_FALLBACK_EXPECT, bytes.fromhex("22 d8 4f f4 7c 63"))
        self.assertEqual(p.GNSS_EPO_FALLBACK_NEW, bytes.fromhex("4e d8"))

        self.assertEqual(p.GNSS_EPO_FDLEAK_OFF, 0x0001D422 - p.SENSOR_BASE_ADDR)
        self.assertEqual(p.GNSS_EPO_FDLEAK_EXPECT, bytes.fromhex("df 23 cc e7"))
        self.assertEqual(p.GNSS_EPO_FDLEAK_NEW, bytes.fromhex("0d e0"))

    @unittest.skipUnless(os.path.isfile(VELA_AP_PATH), "unpacked vela_ap.bin not present")
    def test_apply_gnss_altitude_on_real_vela_ap(self):
        with open(VELA_AP_PATH, "rb") as f:
            stock = f.read()

        args = p.parse_args(["in.zip", "--fix-gnss-altitude", "--dry-run"])
        patched, notes = p.apply_patches(stock, args)

        self.assertEqual(len(patched), len(stock))
        self.assertEqual(len(notes), 5)
        diffs = [i for i in range(len(stock)) if stock[i] != patched[i]]
        self.assertEqual(
            diffs,
            [
                0x7A99E2, 0x7A99E3, 0x7A99E4, 0x7A99E5,
                0x7A9A56, 0x7A9A57, 0x7A9A58, 0x7A9A59,
                0x7A9A78, 0x7A9A79,
                0x7A9A94, 0x7A9A95,
                0x7A9AE0, 0x7A9AE1,
            ],
        )
        self.assertEqual(patched[0x7A99E2:0x7A99E6], bytes.fromhex("00 bf 00 bf"))
        self.assertEqual(patched[0x7A9A56:0x7A9A5A], bytes.fromhex("00 bf 00 bf"))
        self.assertEqual(patched[0x7A9A78:0x7A9A7A], bytes.fromhex("00 bf"))
        self.assertEqual(patched[0x7A9A94:0x7A9A96], bytes.fromhex("00 bf"))
        self.assertEqual(patched[0x7A9AE0:0x7A9AE2], bytes.fromhex("00 bf"))

    @unittest.skipUnless(
        os.path.isfile(VELA_SENSOR_PATH), "unpacked vela_sensor.bin not present"
    )
    def test_apply_gnss_epo_on_real_vela_sensor(self):
        with open(VELA_SENSOR_PATH, "rb") as f:
            stock = f.read()

        args = p.parse_args(["in.zip", "--fix-gnss-epo", "--dry-run"])
        patched, notes = p.apply_sensor_patches(stock, args)

        self.assertEqual(len(patched), len(stock))
        self.assertEqual(len(notes), 2)
        diffs = [i for i in range(len(stock)) if stock[i] != patched[i]]
        self.assertEqual(diffs, [0x13402, 0x13422, 0x13423])
        self.assertEqual(patched[0x13402:0x13404], bytes.fromhex("4e d8"))
        self.assertEqual(patched[0x13422:0x13424], bytes.fromhex("0d e0"))


if __name__ == "__main__":
    unittest.main()
