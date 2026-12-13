#!/usr/bin/env python3
"""Extract reviewed health/sensor tables from the pinned AP; no device I/O."""
import hashlib
import json
import struct

from audit_o65m_runtime import ROOT, BASE, EXPECTED_AP, IMAGE_DIR


def main():
    data = (IMAGE_DIR / 'vela_ap.bin').read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_AP:
        raise SystemExit('AP hash mismatch')

    def u32(address):
        return struct.unpack_from('<I', data, address - BASE)[0]

    def string(address):
        offset = address - BASE
        assert 0 <= offset < len(data)
        end = data.index(b'\0', offset, min(offset + 512, len(data)))
        return data[offset:end].decode('ascii')

    def topic(address):
        return {'metadata': hex(address), 'name': string(u32(address)),
                'record_bytes': struct.unpack_from('<H', data, address - BASE + 4)[0],
                'print_callback': hex(u32(address + 8))}

    health_methods = []
    for address in range(0x618742B0, 0x61874320, 16):
        health_methods.append({'name': string(u32(address)),
                               'function': hex(u32(address + 12))})
    sensors = []
    for index in range(9):
        method = 0x6187A2D8 + index * 32
        meta = u32(0x6187A418 + index * 8)
        assert u32(method + 4) >> 16 == index
        assert u32(method + 12) == 0x60D69E69
        sensors.append({'index': index, 'subscribe': string(u32(method)),
                        'unsubscribe': string(u32(method + 16)),
                        'topic': topic(meta) if meta else None,
                        'callback': hex(u32(0x6187A41C + index * 8))})
    # Literal pools for reviewed subscribe/get_hr/get read paths.
    for address in (0x60D58420, 0x60D58564, 0x60D58AB4):
        assert u32(address) == 0x61224560
    assert string(u32(0x60D58AB8)) == 'value'
    assert string(u32(0x60D58ABC)) == 'data'
    report = {
        'firmware': '3.110.078', 'ap_sha256': EXPECTED_AP,
        'device_verified': False,
        'health': {
            'methods': health_methods,
            'heart_rate_topic': topic(0x61224560),
            'subscribe': '0x60d58308', 'get_hr': '0x60d584e0',
            'topic_callback': '0x60d58568', 'get': '0x60d588c0',
            'reviewed_behavior': 'subscribe/get_hr use algo_heartrate. Callback reads the 32-bit field at record offset 8 and converts it to one JS integer. get serializes that field as data.value; this reviewed path does not copy raw optical channels or beat intervals.'
        },
        'sensor': {'method_table': '0x6187a2d8', 'topic_table': '0x6187a418',
                   'subscribe': '0x60d69e68',
                   'reviewed_bound_check': '0x60d69e98 compares method magic against 8; unsigned higher values branch to error.',
                   'entries': sensors},
        'native_topics': [topic(0x61212BC8), topic(0x612130B0)],
        'hbeat_print_format': string(0x61212B84),
        'capture_ppg_header': string(0x612309AC),
        'limits': ['Static tables do not prove live publishers or installed hardware for every named sensor.',
                   'No verified RPK or retail Bluetooth route to raw PPG.',
                   'hbeat is not established as an interval stream. Upstream NuttX defines beat in times/minute.',
                   'External protocol definitions are comparison evidence, not confirmed wire compatibility.']
    }
    output = ROOT / 'analysis/health-sensor-interface-audit.json'
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('Verified AP hash; extracted 7 health methods, 9 sensor entries and 2 native topics.')
    print(output)


if __name__ == '__main__':
    main()
