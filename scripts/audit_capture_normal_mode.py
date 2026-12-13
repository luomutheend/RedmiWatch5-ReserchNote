#!/usr/bin/env python3
"""Read-only audit of capture startup and PPG mapping in pinned o65m firmware.

No Bluetooth, firmware editing, command encoding, or watch I/O. Branch scans
are candidates, not a complete control-flow graph: indirect calls are unresolved.
"""
import hashlib
import json
import struct

from audit_o65m_runtime import ROOT, BASE, EXPECTED_AP, IMAGE_DIR


def main():
    data = (IMAGE_DIR / 'vela_ap.bin').read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_AP:
        raise SystemExit('AP hash mismatch')
    u32 = lambda address: struct.unpack_from('<I', data, address - BASE)[0]
    u16 = lambda address: struct.unpack_from('<H', data, address - BASE)[0]

    def string(address):
        offset = address - BASE
        assert 0 <= offset < len(data)
        return data[offset:data.index(b'\0', offset, offset + 512)].decode('ascii')

    def references(address):
        needle = struct.pack('<I', address)
        pos = 0
        out = []
        while (pos := data.find(needle, pos)) >= 0:
            if pos % 4 == 0:
                out.append(hex(BASE + pos))
            pos += 1
        return out

    targets = {0x6090256C, 0x6091EA1C, 0x609196B0, 0x6091AC90}
    branches = {hex(address): [] for address in targets}
    for pos in range(0, len(data) - 3, 2):
        first, second = struct.unpack_from('<HH', data, pos)
        if first & 0xF800 != 0xF000 or second & 0xD000 not in (0x9000, 0xD000):
            continue
        sign = (first >> 10) & 1
        i1 = 1 ^ ((second >> 13) & 1) ^ sign
        i2 = 1 ^ ((second >> 11) & 1) ^ sign
        delta = (sign << 24) | (i1 << 23) | (i2 << 22) | ((first & 1023) << 12) | ((second & 2047) << 1)
        if sign:
            delta -= 1 << 25
        target = BASE + pos + 4 + delta
        if target in targets:
            branches[hex(target)].append({'address': hex(BASE + pos),
                                         'kind': 'BL' if second & 0xD000 == 0xD000 else 'B.W'})

    # Reviewed instructions and literal pools, checked before reporting semantics.
    for address, expected in {
        0x6090258C: 'c4b2',  # uxtb r4,r0
        0x6090258E: '012c',  # cmp r4,#1
        0x60902590: '1c70',  # strb r4,[r3] -- cached mode
        0x60902592: '02d0',  # beq launch branch
        0x609025A8: '2c70',  # strb r4,[r5] -- started flag
        0x6091966A: '0a2b',  # internal transport tag
        0x6091E218: '0a2b',  # capture command id
        0x6091E21E: '0b2b',  # confirm command id
        0x6091F03C: '0a3b',  # type - 10
        0x6091F03E: '162b',  # table index <= 22
    }.items():
        wanted = bytes.fromhex(expected)
        assert data[address - BASE:address - BASE + len(wanted)] == wanted, hex(address)
    assert string(u32(0x609025AC)) == 'persist.system_mode'
    assert string(u32(0x609025B8)) == 'miwear_capture_service &'
    assert u32(0x609025B0) == 0x61B80701
    assert u32(0x609025B4) == 0x61B80700
    assert u32(0x61180734) == 0x6091EA1D
    assert u32(0x6091F054) == 0x61232024

    topics = []
    for kind in range(10, 33):
        meta = u32(0x61232024 + (kind - 10) * 4)
        topics.append({'capture_type': kind, 'metadata': hex(meta),
                       'topic': string(u32(meta)) if meta else None})
    assert topics[17]['topic'] == 'sensor_ppgq'
    assert 0x6091D100 + 2 * u16(0x6091D100 + 27 * 2) == 0x6091D7BC
    report = {
        'ap_sha256': EXPECTED_AP, 'device_verified': False,
        'startup': {'gate': '0x6090256c', 'required_stored_mode': 1,
                    'cached_mode': '0x61b80701', 'started_flag': '0x61b80700',
                    'main_entry': '0x6091ea1c',
                    'entry_pointer_references': references(0x6091EA1D),
                    'command_string_references': references(0x61225B14),
                    'reviewed_effect': 'On launch, started flag receives r4 (the low byte of the stored mode). A branch-only change admitting mode 0 would leave started flag 0.'},
        'candidate_direct_branches': branches,
        'transport': {'listener_registration': '0x60919620',
                      'listener': '0x60919664', 'decoder': '0x6091e3c4',
                      'decoded_dispatch': '0x6091e210',
                      'internal_tag_10': 'MIWEAR_PB, per exact-image decoder diagnostic; not a standalone enable command',
                      'capture_command_id': 10, 'confirm_command_id': 11,
                      'mode_switch_handler': '0x60b4fe04'},
        'capture_topic_table': topics,
        'ppgq_worker': {'type': 27, 'factory_case': '0x6091d7bc',
                       'diagnostic': string(0x612314E8),
                       'note': 'Static mapping, not verified wire request or live samples.'},
        'conclusion': 'No demonstrated normal-mode launcher. Native direct launch is a research candidate; opening a Quick App or sending a capture request is not shown to launch the dormant service.',
        'scan_limits': 'Aligned literal references and Thumb BL/B.W candidates only; not proof that no indirect, dynamically constructed, or cross-image route exists.'
    }
    output = ROOT / 'analysis/capture-normal-mode-audit.json'
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('Pinned AP verified. Startup gate, separate flags, protocol dispatch and type 27 PPG mapping verified statically.')
    print(output)


if __name__ == '__main__':
    main()
