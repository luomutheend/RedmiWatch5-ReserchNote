#!/usr/bin/env python3
"""Read-only decoding of the pinned o65m Quick App loadLibrary implementation.

Reads the firmware's serialized atom slot map (including free slots), then
decodes its optimized QuickJS function using the reviewed upstream opcode
definitions. Does not evaluate JavaScript or execute firmware.
"""
import hashlib
import json
import re
import struct

from audit_o65m_runtime import ROOT, BASE, EXPECTED_AP, IMAGE_DIR


def main():
    data = (IMAGE_DIR / 'vela_ap.bin').read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_AP:
        raise SystemExit('AP hash mismatch')
    u32 = lambda addr: struct.unpack_from('<I', data, addr - BASE)[0]
    # Serialized runtime metadata followed by hash buckets, slot states, strings.
    assert u32(0x618A210C) == 2398
    assert u32(0x618A2110) == 1946
    atoms = {}
    cursor = 0x618A5698
    for atom_id in range(2398):
        if u32(0x618A311C + 4 * atom_id) != 0xFFFFFFFF:
            continue  # free slot: no corresponding string record
        size, refs, length, hash_value, next_hash = struct.unpack_from('<5I', data, cursor - BASE)
        wide, length = length >> 31, length & 0x7FFFFFFF
        assert refs == 1 and size % 4 == 0 and size >= 20 + length * (wide + 1)
        raw = data[cursor + 20 - BASE:cursor + 20 - BASE + length * (wide + 1)]
        atoms[atom_id] = raw.decode('utf-16le' if wide else 'latin1')
        cursor += size
    assert len(atoms) == 1946 and cursor == 0x618B6434
    assert atoms[0x4F3] == 'loadLibrary' and atoms[0x4F4] == 'WECHAT_APP'

    source = (ROOT / 'analysis/upstream/quickjs-opcode.h').read_text()
    source = re.sub(r'#ifdef CONFIG_BIGNUM.*?#endif', '', source, flags=re.S)
    ops = re.findall(r'^DEF\(\s*(\w+),\s*(\d+),\s*\d+,\s*\d+,\s*(\w+)\)', source, re.M)
    # Uppercase DEF excludes temporary compiler-only opcodes; includes short ops.
    assert ops[0xAC][0] == 'strict_neq' and ops[0xE8][0] == 'if_false8'
    cursor = 0x61894BAB
    assert data[cursor - BASE:cursor - BASE + 4] == bytes.fromhex('0e 43 06 01')
    cursor += 4  # bytecode tag, 16-bit function flags, JS mode

    def leb():
        nonlocal cursor
        result = shift = 0
        while True:
            v = data[cursor - BASE]
            cursor += 1
            result |= (v & 127) << shift
            if not v & 128:
                return result
            shift += 7
            assert shift < 35

    fields = dict(zip(['name', 'args', 'vars', 'defined_args', 'stack', 'closures',
                       'constants', 'code_bytes', 'locals'], [leb() for _ in range(9)]))
    assert fields['args'] == 1 and fields['code_bytes'] == 90 and fields['constants'] == 0
    for _ in range(fields['locals']):
        leb(); leb(); leb(); cursor += 1
    closures = []
    for _ in range(fields['closures']):
        atom, index = leb(), leb()
        flags = data[cursor - BASE]
        cursor += 1
        closures.append({'name': atoms[atom >> 1], 'index': index, 'flags': flags})
    assert cursor == 0x61894BCE
    start, end = cursor, cursor + fields['code_bytes']
    decoded = []
    while cursor < end:
        name, size, fmt = ops[data[cursor - BASE]]
        size = int(size)
        raw = data[cursor + 1 - BASE:cursor + size - BASE]
        arg = ''
        if 'atom' in fmt:
            arg = atoms[int.from_bytes(raw[:4], 'little')]
        elif fmt == 'label8':
            arg = hex(cursor + 1 + int.from_bytes(raw, 'little', signed=True))
        elif size > 1:
            arg = str(int.from_bytes(raw, 'little'))
        decoded.append({'address': hex(cursor), 'opcode': name, 'argument': arg})
        cursor += size
    assert cursor == end
    # The enclosing object binds constant-pool function 87 to loadLibrary.
    binding = bytes.fromhex('be 57 4d f3 04 00 00 4c f3 04 00 00')
    binding_address = BASE + data.index(binding)
    report = {
        'ap_sha256': EXPECTED_AP, 'device_verified': False,
        'atom_count': len(atoms), 'binding_address': hex(binding_address),
        'function_record': '0x61894bab', 'function_fields': fields,
        'closures': closures, 'code_start': hex(start), 'code_end': hex(end),
        'instructions': decoded,
        'conclusion': 'Cached object lookup first; otherwise non-WECHAT_APP names return null. WECHAT_APP resolves globalThis.aiot.features.wechat and optionally calls init({package: context.packageName}). No arbitrary ELF/path loader in this function.'
    }
    (ROOT / 'analysis/quickapp-bridge-audit.json').write_text(json.dumps(report, indent=2) + '\n')
    text = '\n'.join(f'{x["address"]}: {x["opcode"]:20} {x["argument"]}' for x in decoded)
    (ROOT / 'analysis/disassembly/quickapp-loadLibrary.txt').write_text(text + '\n')
    print(report['conclusion'])
    print(f'Decoded {len(decoded)} instructions / {end-start} bytes, {len(atoms)} mapped atoms.')


if __name__ == '__main__':
    main()
