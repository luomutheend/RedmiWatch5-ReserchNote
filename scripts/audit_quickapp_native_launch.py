#!/usr/bin/env python3
"""Pin the reviewed native:// route and distinguish UI apps from shell builtins.

Static evidence only. Does not enumerate a live app registry or send watch I/O.
"""
import hashlib
import json
import struct

from audit_o65m_runtime import BASE, EXPECTED_AP, IMAGE_DIR, ROOT


def main():
    data = (IMAGE_DIR / 'vela_ap.bin').read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_AP:
        raise SystemExit('Wrong AP image')

    def word(address):
        return struct.unpack_from('<I', data, address - BASE)[0]

    def string(address):
        offset = address - BASE
        end = data.index(b'\0', offset, offset + 256)
        return data[offset:end].decode('ascii')

    def refs(address):
        needle = struct.pack('<I', address)
        result, pos = [], 0
        while (pos := data.find(needle, pos)) >= 0:
            if pos % 4 == 0:
                result.append(hex(BASE + pos))
            pos += 1
        return result

    pointers = {
        0x618743E8: 0x618743E0,  # jumpApp method name
        0x618743F4: 0x60D58B55,  # method implementation
        0x60D58BF0: 0x61874360,  # native:// literal
        0x60A4A288: 0x60A49D69,  # queued event handler
        0x60A49D94: 0x61A7CB30,  # navigation interface
        0x61A7CB38: 0x60EA6541,  # navigate_app
        0x60EA65B4: 0x61A7D770,  # app registry structure
        0x61A7D788: 0x618FB970,  # app registry interface
        0x618FB9C4: 0x60F031D5,  # lookup by name
        0x60F03268: 0x61A7D770,  # same registry in name lookup
        0x61180728: 0x6117FF04,  # shell builtin name
        0x61180734: 0x6091EA1D,  # shell builtin entry
    }
    for address, expected in pointers.items():
        if word(address) != expected:
            raise SystemExit(f'Pointer mismatch at {address:#x}')
    expected_strings = {0x618743E0: 'jumpApp', 0x61874360: 'native://',
                        0x6117FF04: 'miwear_capture_service',
                        0x611CA8BC: '/', 0x6196B530: '?'}
    for address, expected in expected_strings.items():
        if string(address) != expected:
            raise SystemExit(f'String mismatch at {address:#x}')
    report = {
        'ap_sha256': EXPECTED_AP,
        'route': ['jumpApp 0x60d58b54', 'queue native navigation 0x60a4a218',
                  'event callback 0x60a49d68', 'navigate_app 0x60ea6540',
                  'app-name lookup 0x60f031d4', 'registry lookup 0x60ea2d50'],
        'checked_pointers': {hex(k): hex(v) for k, v in pointers.items()},
        'checked_strings': {hex(k): v for k, v in expected_strings.items()},
        'capture_builtin_name_aligned_references': refs(0x6117FF04),
        'capture_main_thumb_pointer_aligned_references': refs(0x6091EA1D),
        'lookup_failure_diagnostic': string(0x618D3FB0),
        'conclusion': 'Reviewed route requires a UI registry target; no shell fallback found.',
        'limitations': [
            'No live registry enumeration; dynamic aliases and unrelated routes not excluded.',
            'jumpApp returns a true value without propagating asynchronous launch failure.',
            'Aligned reference scans do not exhaust indirect calls or constructed strings.',
        ],
    }
    (ROOT / 'analysis/quickapp-native-launch-audit.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Native navigation pointer chain verified against the pinned AP.')
    print('Capture builtin name references:', report['capture_builtin_name_aligned_references'])


if __name__ == '__main__':
    main()
