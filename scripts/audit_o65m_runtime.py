#!/usr/bin/env python3
"""Read-only firmware audit. No extraction to device, patching or flashing.

Run from the project root: python3 scripts/audit_o65m_runtime.py
Writes a JSON evidence report under analysis/; all addresses apply only to the
SHA-256-pinned AP image. String absence is NOT proof of absence of stripped code.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]
IMAGE_DIR = ROOT / 'fwbins' / 'unpacked'
BASE = 0x605C0000
EXPECTED_AP = '5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400'
LUA_SIGNATURES = [b'Lua 5.', b'LuaJIT', b'lua_newstate', b'luaL_newstate',
                  b'lua_pcall', b'lua_load', b'luaopen_', b'luaL_load', b'\x1bLua']


def positions(data, needle):
    return [m.start() for m in re.finditer(re.escape(needle), data)]


def stream_hash(stream):
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(block)
    return digest.hexdigest()


def main():
    ap = (IMAGE_DIR / 'vela_ap.bin').read_bytes()
    if hashlib.sha256(ap).hexdigest() != EXPECTED_AP:
        raise SystemExit('AP image hash mismatch; do not reuse these addresses.')
    images = []
    for path in sorted(IMAGE_DIR.glob('*.bin')):
        data = path.read_bytes()
        matches = {needle.decode('ascii', errors='backslashreplace'):
                   [hex(off) for off in positions(data, needle)]
                   for needle in LUA_SIGNATURES if needle in data}
        images.append({'image': path.name, 'bytes': len(data), 'lua_signatures': matches})

    def cstring(address):
        offset = address - BASE
        if not 0 <= offset < len(ap):
            return None
        end = ap.find(b'\0', offset, offset + 256)
        return ap[offset:end].decode('ascii') if end >= 0 else None

    def refs(address):
        return [hex(BASE + off) for off in positions(ap, struct.pack('<I', address))]

    # Verified table offsets; retain metadata instead of guessing from strings.
    nsh = []
    for address in [0x611F6F0C, 0x611F6FCC, 0x611F701C]:
        name, entry, argc, usage = struct.unpack_from('<4I', ap, address - BASE)
        nsh.append({'table_address': hex(address), 'name': cstring(name),
                    'callable': hex(entry), 'argc_field': hex(argc), 'usage': cstring(usage)})
    builtins = []
    for address in [0x611801E8, 0x611805D8, 0x61180728, 0x61180A70]:
        name, priority, stack, entry = struct.unpack_from('<4I', ap, address - BASE)
        builtins.append({'table_address': hex(address), 'name': cstring(name),
                         'priority': priority, 'stack': stack, 'callable': hex(entry)})
    observations = []
    for address in [0x61173548, 0x611F8194, 0x61226498, 0x61225B00,
                    0x612DBF28, 0x618B2E88, 0x618AFE38,
                    0x61225B14, 0x6122F5CC, 0x6122FCEC,
                    0x612309AC, 0x61230B58, 0x612318F8]:
        observations.append({'address': hex(address), 'string': cstring(address),
                             'literal_pointer_refs': refs(address)})

    sensor_topics = []
    for address in [0x612130B0, 0x61212BC8]:
        name, size, callback = struct.unpack_from('<3I', ap, address - BASE)
        sensor_topics.append({'metadata_address': hex(address), 'name': cstring(name),
                              'record_bytes': size, 'print_callback': hex(callback)})
    # Extract bounded, NUL-terminated help and scripts as data; never execute them.
    for name, prefix in {
        'uorb-listener-help.txt': b'\nUtility to listen on uORB topics',
        'rcS.txt': b'echo "rc init start..."',
        'rc.sysinit.txt': b'echo "sysinit start..."',
    }.items():
        start = ap.index(prefix)
        end = ap.index(b'\0', start)
        (ROOT / 'analysis' / name).write_text(ap[start:end].decode('ascii'))

    archive_changes = []
    archive_comparison = 'not performed: one or both archives missing'
    stock, modified = ROOT / '3.110.078.zip', ROOT / '3.110.078_Mod_App.zip'
    if stock.exists() and modified.exists():
        with zipfile.ZipFile(stock) as a, zipfile.ZipFile(modified) as b:
            left = {i.filename for i in a.infolist() if not i.is_dir()}
            right = {i.filename for i in b.infolist() if not i.is_dir()}
            for name in sorted(left | right):
                hashes = []
                for z, names in [(a, left), (b, right)]:
                    if name in names:
                        with z.open(name) as f:
                            hashes.append(stream_hash(f))
                    else:
                        hashes.append(None)
                if hashes[0] != hashes[1]:
                    archive_changes.append({'name': name, 'stock_sha256': hashes[0],
                                            'modified_sha256': hashes[1]})
        archive_comparison = 'uncompressed contents compared with SHA-256 for every file'

    report = {'ap_sha256': EXPECTED_AP, 'ap_base': hex(BASE), 'image_scans': images,
              'nsh_commands': nsh, 'builtin_programs': builtins,
              'sensor_topics': sensor_topics,
              'string_observations': observations,
              'archive_comparison': archive_comparison, 'archive_changes': archive_changes,
              'interpretation': {
                  'lua': 'No listed Lua runtime signatures found if all lua_signatures maps are empty. Not proof that stripped or dynamically supplied code is absent.',
                  'lua_directory': 'The literal lua is referenced by a recursive directory walker at 0x60b49d90 which skips that name. It is not an interpreter entry.',
                  'insmod': 'The command handler at 0x60820128 calls the native loader at 0x605c36a8 (separately inspected Thumb disassembly).',
                  'adb': 'Registered binary and a property-linked adbd & launch path exist. Retail reachability, mode selection, authentication and connector wiring are unverified.',
                  'quickapp': 'service.health and loadLibrary strings alone do not establish raw PPG access or arbitrary native-library loading.',
                  'capture': 'Registered capture service and uorb_listener are present. Separately inspected routine 0x6090256c checks parsed persist.system_mode == 1 before launching miwear_capture_service. This is not permission or a procedure to change the mode; retail activation and Bluetooth protocol remain unverified.',
                  'hbeat': '16-byte topic metadata does not establish RR intervals, units, or a live publisher; do not substitute it for validated beat intervals.'},
              'device_verified': False}
    output = ROOT / 'analysis' / 'runtime-audit.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(f'Scanned {len(images)} images; Lua signature hits: {sum(bool(x["lua_signatures"]) for x in images)}')
    print('NSH:', ', '.join(x['name'] for x in nsh))
    print('Builtins:', ', '.join(x['name'] for x in builtins))
    print('Changed archive members:', ', '.join(x['name'] for x in archive_changes))
    print(output)


if __name__ == '__main__':
    main()
