#!/usr/bin/env python3
"""Prepare an offline, experimental o65m OTA with six games removed.

Preserves stock ROMFS offsets, hierarchy and partition size. Unlinks and zeros
removed regular files, updates the app index, and recalculates ROMFS checksums.
Never communicates with a watch or executes the firmware's ota.sh.
"""
import copy
import hashlib
import json
from pathlib import Path
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'firmware_probe_room'
EXPECTED = '67456d78cab3d1be04909436108a4bce8fd1fee42a09318e96f03abe438ae86d'
REMOVE = {
    'com.xiaomi.vela.dadishu.rpk': 'Whack-a-Mole',
    'com.vela.minigame.colorblock.rpk': 'Color Blocks',
    'com.vela.minigame.2048.rpk': '2048',
    'com.vela.game.bridge.rpk': 'Bridge',
    'com.application.watch.24count.rpk': '24-point',
    'com.application.N67.MemoryCard.rpk': 'Memory Cards',
}


def align(n):
    return (n + 15) & ~15


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checksum(data):
    assert len(data) % 4 == 0
    return sum(v[0] for v in struct.iter_unpack('>I', data)) & 0xffffffff


def parse(data):
    assert data[:8] == b'-rom1fs-'
    size = struct.unpack_from('>I', data, 8)[0]
    assert 16 < size <= len(data)
    assert checksum(data[:min(512, size)]) == 0
    root = align(data.index(0, 16) + 1)
    nodes, files = {}, {}

    def walk(offset, prefix=''):
        while offset:
            assert offset % 16 == 0 and offset not in nodes
            assert root <= offset < size - 16
            nxt, spec, length, _ = struct.unpack_from('>4I', data, offset)
            end = data.index(0, offset + 16, size)
            name = data[offset + 16:end].decode('utf-8')
            assert '/' not in name
            start = align(end + 1)
            assert start + length <= size
            assert checksum(data[offset:start]) == 0
            path = prefix + name
            node = dict(offset=offset, next=nxt & ~15, kind=nxt & 7,
                        flags=nxt & 15, spec=spec, size=length,
                        start=start, path=path)
            nodes[offset] = node
            if name not in ('.', '..'):
                if node['kind'] == 1:
                    walk(spec, path + '/')
                else:
                    assert node['kind'] == 2
                    assert path not in files
                    files[path] = node
            offset = nxt & ~15

    walk(root)
    for node in nodes.values():
        if node['kind'] in (0, 1):
            assert node['spec'] in nodes
    return nodes, files


def content(data, node):
    return data[node['start']:node['start'] + node['size']]


def main():
    OUT.mkdir(exist_ok=True)
    output = OUT / '3.110.078_ProbeRoom_EXPERIMENTAL.zip'
    assert not output.exists(), 'Refusing to overwrite an existing artifact'
    with zipfile.ZipFile(ROOT / '3.110.078.zip') as stock:
        assert len(stock.namelist()) == len(set(stock.namelist())) == 33
        original = stock.read('vela_quickapp.bin')
        assert digest(original) == EXPECTED
        nodes, files = parse(original)
        assert set(REMOVE) <= files.keys()
        info = json.loads(content(original, files['rpk_info.json']))
        assert len(info['appList']) == 21
        removed_apps = [a for a in info['appList'] if a['fileName'] in REMOVE]
        assert len(removed_apps) == 6
        info['appList'] = [a for a in info['appList'] if a['fileName'] not in REMOVE]
        assert len({a['package'] for a in info['appList']}) == 15
        patched = bytearray(original)
        removed_offsets = {files[name]['offset'] for name in REMOVE}
        # Removal targets are root regular files, never a directory or link target.
        assert all(n['spec'] not in removed_offsets for n in nodes.values())
        changed_headers = set()
        for offset, node in nodes.items():
            if offset in removed_offsets:
                continue
            nxt = node['next']
            while nxt in removed_offsets:
                nxt = nodes[nxt]['next']
            if nxt != node['next']:
                struct.pack_into('>I', patched, offset, nxt | node['flags'])
                changed_headers.add(offset)
        backup = OUT / 'removed_games'
        backup.mkdir(exist_ok=True)
        for name in REMOVE:
            node = files[name]
            (backup / name).write_bytes(content(original, node))
            end = align(node['start'] + node['size'])
            patched[node['offset']:end] = bytes(end - node['offset'])
        index = files['rpk_info.json']
        encoded = (json.dumps(info, indent=4, ensure_ascii=False) + '\n').encode()
        assert len(encoded) <= index['size']
        patched[index['start']:index['start'] + index['size']] = encoded.ljust(index['size'], b'\0')
        struct.pack_into('>I', patched, index['offset'] + 8, len(encoded))
        changed_headers.add(index['offset'])
        for offset in changed_headers:
            struct.pack_into('>I', patched, offset + 12, 0)
            value = -checksum(patched[offset:nodes[offset]['start']]) & 0xffffffff
            struct.pack_into('>I', patched, offset + 12, value)
        struct.pack_into('>I', patched, 12, 0)
        struct.pack_into('>I', patched, 12, -checksum(patched[:512]) & 0xffffffff)
        checked_nodes, checked_files = parse(patched)
        assert len(patched) == len(original)
        assert set(checked_files) == set(files) - set(REMOVE)
        preserved = {}
        for name, node in checked_files.items():
            if name == 'rpk_info.json':
                continue
            assert node == files[name] or all(node[k] == files[name][k] for k in node if k != 'next')
            assert content(patched, node) == content(original, files[name])
            preserved[name] = digest(content(patched, node))
        for app in info['appList']:
            assert app['fileName'] in checked_files
        assert any(a['package'] == 'com.tencent.wechatrtos' for a in info['appList'])
        assert any(a['package'] == 'com.xiaomi.smarthome.watch' for a in info['appList'])
        assert json.loads(content(patched, checked_files['rpk_info.json'])) == info
        expected_hashes = {}
        with zipfile.ZipFile(output, 'w') as target:
            target.comment = stock.comment
            for member in stock.infolist():
                data = bytes(patched) if member.filename == 'vela_quickapp.bin' else stock.read(member)
                expected_hashes[member.filename] = digest(data)
                target.writestr(copy.copy(member), data)
        changes = []
        with zipfile.ZipFile(output) as verified:
            assert verified.namelist() == stock.namelist()
            assert verified.testzip() is None
            for name in verified.namelist():
                actual = digest(verified.read(name))
                assert actual == expected_hashes[name]
                if actual != digest(stock.read(name)):
                    changes.append(name)
        assert changes == ['vela_quickapp.bin']
    report = dict(
        device='REDMI Watch 5 eSIM / o65m', version='3.110.078',
        status='OFFLINE VALIDATED; NOT FLASHED OR DEVICE TESTED',
        output=output.name, bytes=output.stat().st_size,
        sha256=digest(output.read_bytes()), source_quickapp_sha256=EXPECTED,
        output_quickapp_sha256=digest(patched), partition_bytes=len(patched),
        changed_archive_members=changes, bundled_app_index_before=21,
        bundled_app_index_after=15, removed_apps=removed_apps,
        removed_labels=REMOVE, preserved_file_hashes=preserved,
        verification=['ZIP CRC and every member SHA-256',
                      'ROMFS superblock and all reachable inode checksums',
                      'Directory hierarchy, link targets and retained payload equality',
                      'Every remaining index entry resolves to a retained RPK',
                      '32 other OTA members byte-identical; ota.sh unchanged'],
        limits=['Full OTA still writes other stock partitions',
                'Partition length unchanged; reduces bundled app count, not partition allocation',
                'Existing installed copies may require factory reset to clear',
                'No proven recovery path or on-watch boot/install validation',
                'No native sensor access or HRV capability added'])
    (OUT / 'validation.json').write_text(json.dumps(report, indent=2) + '\n')
    (OUT / 'SHA256SUMS.txt').write_text(report['sha256'] + '  ' + output.name + '\n')
    print(json.dumps({k: report[k] for k in ['output', 'bytes', 'sha256', 'changed_archive_members', 'bundled_app_index_after']}, indent=2))


if __name__ == '__main__':
    main()
