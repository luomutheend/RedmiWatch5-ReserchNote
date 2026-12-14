#!/usr/bin/env python3
"""Unit tests for scripts/patch_quickapp_romfs.py (no stock firmware required)."""

import io
import json
import os
import tempfile
import unittest
import zipfile

import patch_quickapp_romfs as pq


def make_rpk_bytes(pkg: str, ver_name: str, ver_code: int, payload_size: int = 256) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        manifest = {
            "package": pkg,
            "name": pkg.split(".")[-1],
            "versionName": ver_name,
            "versionCode": ver_code,
        }
        zf.writestr("manifest.json", json.dumps(manifest))
        zf.writestr("app.js", b"console.log('ok');\n" + (b"x" * payload_size))
    return buf.getvalue()


def make_fixture_romfs() -> bytes:
    root = pq.RomfsDir(name="")
    app_list = [
        {
            "fileName": "com.vela.calculator.release.1.0.9.rpk",
            "package": "com.vela.calculator",
            "versionName": "1.0.9",
            "versionCode": 10,
        },
        {
            "fileName": "com.application.vela.woodenfish.rpk",
            "package": "com.application.vela.woodenfish",
            "versionName": "1.0.3",
            "versionCode": 4,
        },
        {
            "fileName": "com.tencent.wechatrtos.release.1.1.0.rpk",
            "package": "com.tencent.wechatrtos",
            "versionName": "1.1.0",
            "versionCode": 2,
        },
    ]
    root.set_file("rpk_info.json", (json.dumps({"appList": app_list}, indent=4) + "\n").encode(), executable=True)
    for item in app_list:
        root.set_file(
            item["fileName"],
            make_rpk_bytes(item["package"], item["versionName"], item["versionCode"]),
        )
    # Add an orphaned duplicate RPK not listed in rpk_info.json
    root.set_file(
        "com.ximalaya.wearsmart.release.5.1.0.rpk",
        make_rpk_bytes("com.ximalaya.wearsmart", "5.1.0", 51, payload_size=2048),
    )
    # Add framework-patches/wchat_65
    fp = pq.RomfsDir(name="framework-patches")
    fp.set_file(
        "config.json",
        json.dumps({"com.tencent.wechatrtos": {"file_list": {"pages/pay/index": "wchat_65/"}}}).encode(),
    )
    wc = pq.RomfsDir(name="wchat_65")
    wc.set_file("index.jsc", b"FAKE_JSC_DATA")
    fp.entries.append(wc)
    root.entries.append(fp)

    return pq.build_romfs("quickapp", root)


class TestPatchQuickappRomfs(unittest.TestCase):
    def test_roundtrip_alignment_and_checksums(self) -> None:
        raw = make_fixture_romfs()
        summary = pq.verify_quickapp_romfs(raw)
        self.assertEqual(summary["vol_name"], "quickapp")
        self.assertEqual(summary["app_count"], 3)
        self.assertEqual(len(raw) % pq.IMAGE_PAD_ALIGN, 0)

    def test_debloat_and_inject_custom_rpk(self) -> None:
        raw = make_fixture_romfs()
        custom_rpk = make_rpk_bytes("com.hrv.o65m", "0.7.0", 13, payload_size=512)
        with tempfile.TemporaryDirectory() as td:
            rpk_path = os.path.join(td, "com.hrv.o65m.release.0.7.0.rpk")
            with open(rpk_path, "wb") as f:
                f.write(custom_rpk)

            patched, notes = pq.transform_quickapp_romfs(
                raw,
                debloat=True,
                inject_paths=[rpk_path],
            )

        summary = pq.verify_quickapp_romfs(patched)
        pkgs = set(summary["packages"])
        self.assertIn("com.vela.calculator", pkgs)
        self.assertIn("com.tencent.wechatrtos", pkgs)
        self.assertIn("com.hrv.o65m", pkgs)
        self.assertNotIn("com.application.vela.woodenfish", pkgs)
        # Orphaned RPK should be pruned
        _, root, _ = pq.parse_romfs(patched)
        self.assertIsNone(root.get_file("com.ximalaya.wearsmart.release.5.1.0.rpk"))
        # WeChat kept -> framework-patches kept
        self.assertIsNotNone(root.get_dir("framework-patches"))
        self.assertTrue(any("Injected custom RPK: com.hrv.o65m" in n for n in notes))

    def test_aggressive_debloat_cleans_framework_patches(self) -> None:
        raw = make_fixture_romfs()
        patched, _ = pq.transform_quickapp_romfs(raw, debloat_aggressive=True)
        summary = pq.verify_quickapp_romfs(patched)
        self.assertEqual(summary["packages"], ["com.vela.calculator"])
        _, root, _ = pq.parse_romfs(patched)
        self.assertIsNone(root.get_dir("framework-patches"))

    def test_inject_ui_boost(self) -> None:
        raw = make_fixture_romfs()
        fake_wasm = b"\x00asm\x01\x00\x00\x00" + b"\x00" * 64
        with tempfile.TemporaryDirectory() as td:
            wasm_path = os.path.join(td, "ui_boost.wasm")
            with open(wasm_path, "wb") as f:
                f.write(fake_wasm)
            patched, notes = pq.transform_quickapp_romfs(
                raw,
                debloat=True,
                ui_boost_wasm_path=wasm_path,
            )

            bad_path = os.path.join(td, "bad.wasm")
            with open(bad_path, "wb") as f:
                f.write(b"NOT_WASM")
            with self.assertRaises(ValueError):
                pq.transform_quickapp_romfs(raw, ui_boost_wasm_path=bad_path)

        summary = pq.verify_quickapp_romfs(patched)
        self.assertIn("com.vela.calculator", summary["packages"])
        _, root, _ = pq.parse_romfs(patched, verify_checksums=True)
        wf = root.get_file("ui_boost.wasm")
        sf = root.get_file("u.sh")
        self.assertIsNotNone(wf)
        self.assertIsNotNone(sf)
        self.assertEqual(wf.data, fake_wasm)
        self.assertTrue(sf.executable)
        self.assertIn(b"/quickapp/ui_boost.wasm", sf.data)
        self.assertTrue(any("Embedded UI Boost daemon" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
