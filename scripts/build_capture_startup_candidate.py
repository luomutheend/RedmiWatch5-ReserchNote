#!/usr/bin/env python3
"""Build an 80-byte offline startup candidate; never write an AP image or OTA.

Requires LLVM clang/objcopy/objdump and LLD. Input is pinned to o65m 3.110.078.
Output under analysis/patches/capture-user-startup is NOT installable firmware.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from audit_o65m_runtime import BASE, EXPECTED_AP, IMAGE_DIR, ROOT
from disassemble_o65m import llvm_tool

START = 0x6090256C
SIZE = 80
OFFSET = START - BASE
OUTPUT = ROOT / 'analysis/patches/capture-user-startup'
ORIGINAL = bytes.fromhex(
    '0022b0b582b000af39460d48c7e900226cf0dadc002807db3846fff487fb094bc4b2'
    '012c1c7002d00837bd46b0bd064d2b78002bf8d10548cef7b2fa2c70f3e7'
    '005b22610107b8610007b861145b2261')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    firmware = IMAGE_DIR / 'vela_ap.bin'
    data = firmware.read_bytes()
    require(sha(data) == EXPECTED_AP, 'Wrong AP image: refusing to build')
    require(data[OFFSET:OFFSET + SIZE] == ORIGINAL, 'Original routine mismatch')
    lld = Path('/opt/homebrew/opt/lld/bin/ld.lld')
    linker = str(lld) if lld.is_file() else shutil.which('ld.lld')
    require(linker is not None, 'Missing ld.lld')
    with tempfile.TemporaryDirectory() as temp:
        obj = Path(temp) / 'startup.o'
        elf = Path(temp) / 'startup.elf'
        binary = Path(temp) / 'candidate.bin'
        subprocess.run([llvm_tool('clang'), '--target=arm-none-eabi',
                        '-mcpu=cortex-m33', '-mthumb', '-c', str(OUTPUT / 'startup.S'),
                        '-o', str(obj)], check=True)
        subprocess.run([linker, '-T', str(OUTPUT / 'link.ld'), str(obj),
                        '-o', str(elf)], check=True)
        subprocess.run([llvm_tool('llvm-objcopy'), '-O', 'binary',
                        '--only-section=.text', str(elf), str(binary)], check=True)
        candidate = binary.read_bytes()
        require(len(candidate) == SIZE, 'Candidate does not fit original routine')
        require(candidate[64:] == ORIGINAL[64:], 'Literal addresses changed')
        disassembly = subprocess.check_output(
            [llvm_tool('llvm-objdump'), '-d', '--triple=thumbv8m.main-none-eabi',
             str(elf)], text=True).replace(str(elf), 'startup.elf')
        modified = data[:OFFSET] + candidate + data[OFFSET + SIZE:]
        restored = modified[:OFFSET] + ORIGINAL + modified[OFFSET + SIZE:]
        require(restored == data, 'In-memory reversal failed')
        manifest = {
            'device': 'o65m / REDMI Watch 5 eSIM', 'firmware': '3.110.078',
            'status': 'offline research candidate; not flashable or device validated',
            'input_file': str(firmware.relative_to(ROOT)),
            'input_sha256': EXPECTED_AP, 'input_size': len(data),
            'virtual_address': hex(START), 'file_offset': hex(OFFSET),
            'replacement_size': SIZE, 'original_hex': ORIGINAL.hex(),
            'replacement_hex': candidate.hex(), 'replacement_sha256': sha(candidate),
            'changed_byte_count': sum(a != b for a, b in zip(ORIGINAL, candidate)),
            'changed_byte_offsets_in_routine': [i for i, (a, b) in
                                               enumerate(zip(ORIGINAL, candidate)) if a != b],
            'hypothetical_modified_ap_sha256': sha(modified),
            'modified_ap_written': False, 'ota_created': False,
            'exact_in_memory_reversal_verified': restored == data,
            'source_sha256': {name: sha((OUTPUT / name).read_bytes())
                              for name in ('startup.S', 'link.ld')},
            'external_calls': {'property_get': '0x6116ef34',
                               'parse_integer': '0x60601c98', 'run_command': '0x608d0b0c'},
            'limitations': [
                'Firmware helpers and hardware are not tested by assembling this candidate.',
                'A zero command status does not prove the background service became ready.',
                'Low-byte integer parsing is inherited; malformed text can parse as USER=0.',
                'No boot verification, image acceptance or recovery route has been established.',
                'No sensor stream or Quick App sample delivery has been demonstrated.'
            ]
        }
        (OUTPUT / 'candidate.bin').write_bytes(candidate)
        (OUTPUT / 'startup.elf').write_bytes(elf.read_bytes())
        (OUTPUT / 'disassembly.txt').write_text(disassembly)
        (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Built {SIZE}-byte offline candidate; {manifest["changed_byte_count"]} bytes differ.')
    print('No AP image, OTA package, or watch state was modified.')


if __name__ == '__main__':
    main()
