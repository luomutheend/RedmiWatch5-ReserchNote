#!/usr/bin/env python3
"""Disassemble a bounded slice of the pinned AP image; never execute firmware.

Usage: python3 scripts/disassemble_o65m.py 0x6090256c 0x50
Requires LLVM clang and llvm-objdump. Literal pools/jump tables may be printed
as instructions: their interpretation still requires manual control-flow review.
"""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

from audit_o65m_runtime import BASE, EXPECTED_AP, IMAGE_DIR


def llvm_tool(name):
    path = Path('/opt/homebrew/opt/llvm/bin') / name
    found = str(path) if path.is_file() else shutil.which(name)
    if not found:
        raise SystemExit(f'Missing LLVM tool: {name}')
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address', type=lambda s: int(s, 0))
    parser.add_argument('size', type=lambda s: int(s, 0))
    args = parser.parse_args()
    firmware = IMAGE_DIR / 'vela_ap.bin'
    data = firmware.read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_AP:
        raise SystemExit('AP image hash mismatch')
    offset = args.address - BASE
    if offset < 0 or args.size <= 0 or offset + args.size > len(data):
        raise SystemExit('Slice outside AP image')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / 'slice.bin').write_bytes(data[offset:offset + args.size])
        source, obj = root / 'slice.s', root / 'slice.o'
        source.write_text('.syntax unified\n.thumb\n.section .text,"ax"\n'
                          '.global snippet\n.thumb_func\nsnippet:\n'
                          '.incbin "slice.bin"\n')
        subprocess.run([llvm_tool('clang'), '--target=arm-none-eabi',
                        '-mcpu=cortex-m33', '-c', str(source), '-o', str(obj)],
                       cwd=root, check=True)
        subprocess.run([llvm_tool('llvm-objdump'), '-d',
                        '--triple=thumbv8m.main-none-eabi',
                        f'--adjust-vma={args.address}', str(obj)], check=True)


if __name__ == '__main__':
    main()
