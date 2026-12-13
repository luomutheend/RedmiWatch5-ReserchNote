#!/usr/bin/env python3
"""Static LLVM disassembly of pinned o65m SBL; never execute firmware.

File includes a 0x1000-byte container header. File offset 0x1000 maps to
0x60002000; code/string pointer checks establish VA = file offset + 0x60001000.
"""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

from audit_o65m_runtime import IMAGE_DIR
from disassemble_o65m import llvm_tool

EXPECTED = '7900684471665921852aee8174f0e9f00651589c0c5d9fe2f5b4d17746c2224d'
BASE = 0x60001000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('address', type=lambda x: int(x, 0))
    parser.add_argument('size', type=lambda x: int(x, 0))
    args = parser.parse_args()
    data = (IMAGE_DIR / 'vela_sbl.bin').read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED:
        raise SystemExit('SBL hash mismatch')
    offset = args.address - BASE
    if offset < 0x1000 or args.size <= 0 or offset + args.size > len(data):
        raise SystemExit('Invalid slice')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / 'slice.bin').write_bytes(data[offset:offset + args.size])
        (root / 'slice.s').write_text('.syntax unified\n.thumb\n.section .text,"ax"\n'
                                    '.global snippet\n.thumb_func\nsnippet:\n.incbin "slice.bin"\n')
        subprocess.run([llvm_tool('clang'), '--target=arm-none-eabi', '-mcpu=cortex-m33',
                        '-c', 'slice.s', '-o', 'slice.o'], cwd=root, check=True)
        subprocess.run([llvm_tool('llvm-objdump'), '-d', '--triple=thumbv8m.main-none-eabi',
                        f'--adjust-vma={args.address}', 'slice.o'], cwd=root, check=True)


if __name__ == '__main__':
    main()
