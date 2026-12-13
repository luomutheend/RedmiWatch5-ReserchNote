#!/usr/bin/env python3
"""Offline o65m AVB and boot-script audit; standard library, no emulator/device I/O.

Reads stock images and the existing 80-byte candidate. Modified image fixtures
exist only in memory. Writes a JSON report and extracted stock boot evidence.
RSA verification uses Python integer arithmetic, never executes firmware.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile

from audit_o65m_runtime import ROOT, IMAGE_DIR, EXPECTED_AP
from prepare_probe_firmware import parse, content

PINNED = {
    'vela_ap.bin': EXPECTED_AP,
    'vela_ap_f.bin': '9acfb3aca986a9935faeff86d50b651ad9f117dd4fd3aea9ab7b3b2117ddf28d',
    'vela_sbl.bin': '7900684471665921852aee8174f0e9f00651589c0c5d9fe2f5b4d17746c2224d',
}
EVIDENCE = ROOT / 'analysis/boot-evidence'


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inspect_avb(data, trusted_key):
    require(len(data) >= 64, 'Missing footer')
    magic, major, minor, original_size, offset, size = struct.unpack_from('>4sIIQQQ', data, len(data) - 64)
    require(magic == b'AVBf' and major == 1, 'Unsupported AVB footer')
    require(original_size <= offset and offset + size <= len(data) - 64, 'Footer bounds')
    header = data[offset:offset + 256]
    require(header[:4] == b'AVB0', 'Missing vbmeta')
    auth_len, aux_len, algorithm = struct.unpack_from('>QQI', header, 12)
    require(algorithm == 1 and 256 + auth_len + aux_len == size, 'Unsupported AVB algorithm/layout')
    auth_start = offset + 256
    aux_start = auth_start + auth_len
    auth = data[auth_start:aux_start]
    aux = data[aux_start:aux_start + aux_len]
    ho, hs, so, ss, ko, ks, _, _, do, ds = struct.unpack_from('>10Q', header, 32)
    require(ho + hs <= auth_len and so + ss <= auth_len and ko + ks <= aux_len
            and do + ds <= aux_len, 'AVB block bounds')
    key = aux[ko:ko + ks]
    bits = struct.unpack_from('>I', key)[0]
    require(bits == 2048 and ks == 520 and hs == 32 and ss == 256, 'RSA2048 layout mismatch')
    digest = hashlib.sha256(header + aux).digest()
    modulus = int.from_bytes(key[8:264], 'big')
    signature = int.from_bytes(auth[so:so + ss], 'big')
    decoded = pow(signature, 65537, modulus).to_bytes(256, 'big')
    der = bytes.fromhex('3031300d060960864801650304020105000420') + digest
    expected = b'\x00\x01' + b'\xff' * (256 - len(der) - 3) + b'\x00' + der
    descriptors = []
    pos = do
    while pos < do + ds:
        tag, following = struct.unpack_from('>QQ', aux, pos)
        length = 16 + following
        require(length >= 132 and pos + length <= do + ds and tag == 2, 'Unexpected descriptor')
        descriptor = aux[pos:pos + length]
        image_size = struct.unpack_from('>Q', descriptor, 16)[0]
        name_len, salt_len, digest_len, flags = struct.unpack_from('>4I', descriptor, 56)
        require(descriptor[24:56].rstrip(b'\0') == b'sha256' and digest_len == 32,
                'Unexpected content hash algorithm')
        require(image_size <= original_size and 132 + name_len + salt_len + digest_len <= length,
                'Hash descriptor bounds')
        name = descriptor[132:132 + name_len].decode()
        salt = descriptor[132 + name_len:132 + name_len + salt_len]
        digest_offset = 132 + name_len + salt_len
        stored = descriptor[digest_offset:digest_offset + digest_len]
        calculated = hashlib.sha256(salt + data[:image_size]).digest()
        descriptors.append({'partition': name, 'covered_size': image_size, 'flags': flags,
                            'stored_digest': stored.hex(), 'calculated_digest': calculated.hex(),
                            'digest_matches': stored == calculated,
                            'digest_file_offset': aux_start + pos + digest_offset})
        pos += length
    return {
        'footer_version': f'{major}.{minor}', 'original_size': original_size,
        'vbmeta_offset': hex(offset), 'vbmeta_size': size,
        'algorithm': 'SHA256_RSA2048', 'flags': struct.unpack_from('>I', header, 120)[0],
        'rollback_index': struct.unpack_from('>Q', header, 112)[0],
        'public_key_sha256': sha(key), 'matches_bootloader_public_key': key == trusted_key,
        'vbmeta_hash_valid': digest == auth[ho:ho + hs],
        'rsa_signature_valid': signature < modulus and decoded == expected,
        'descriptors': descriptors, 'auth_hash_file_offset': auth_start + ho,
        'calculated_vbmeta_digest': digest.hex(),
    }


def main():
    images = {}
    for name in (*PINNED, 'vela_ota.bin'):
        data = (IMAGE_DIR / name).read_bytes()
        if name in PINNED:
            require(sha(data) == PINNED[name], f'Unexpected {name}')
        images[name] = data
    archive = ROOT / 'fwbins/miwear.watch.o65m_v3.110.078_full_5ad78156.bin'
    with zipfile.ZipFile(archive) as z:
        for name, data in images.items():
            require(z.read(name) == data, f'Archive member mismatch: {name}')
        archive_info = {'sha256': sha(archive.read_bytes()), 'member_count': len(z.infolist()),
                        'members': z.namelist(), 'zip_comment_length': len(z.comment),
                        'matching_checked_images': list(images)}
    extracted = []
    for name, data in images.items():
        for match in re.finditer(b'-rom1fs-', data):
            try:
                _, files = parse(data[match.start():])
            except (AssertionError, ValueError, UnicodeDecodeError):
                continue
            for path, node in files.items():
                if not (path.endswith(('.sh', 'rcS', 'key.avb')) or 'rc.sysinit' in path):
                    continue
                require(not Path(path).is_absolute() and '..' not in Path(path).parts, 'Unsafe path')
                payload = content(data[match.start():], node)
                dest = EVIDENCE / name.removesuffix('.bin') / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(payload)
                extracted.append({'image': name, 'path': path,
                                  'file_offset': hex(match.start() + node['start']),
                                  'size': len(payload), 'sha256': sha(payload)})
    trusted_key = (EVIDENCE / 'vela_sbl/ssl/curl/key.avb').read_bytes()
    results = {name: inspect_avb(images[name], trusted_key)
               for name in ('vela_ap.bin', 'vela_ap_f.bin', 'vela_ota.bin')}
    for name, result in results.items():
        require(result['rsa_signature_valid'] and result['vbmeta_hash_valid']
                and result['matches_bootloader_public_key']
                and all(d['digest_matches'] for d in result['descriptors']), f'Stock validation failed: {name}')
    candidate_root = ROOT / 'analysis/patches/capture-user-startup'
    candidate = (candidate_root / 'candidate.bin').read_bytes()
    manifest = json.loads((candidate_root / 'manifest.json').read_text())
    require(len(candidate) == 80 and sha(candidate) == manifest['replacement_sha256'], 'Wrong candidate')
    patched = bytearray(images['vela_ap.bin'])
    patch_offset = int(manifest['file_offset'], 0)
    require(bytes(patched[patch_offset:patch_offset + 80]).hex() == manifest['original_hex'], 'Original routine mismatch')
    patched[patch_offset:patch_offset + 80] = candidate
    patch_result = inspect_avb(patched, trusted_key)
    require(not patch_result['descriptors'][0]['digest_matches'], 'Expected payload hash failure')
    require(patch_result['rsa_signature_valid'], 'Unchanged metadata signature should still be valid')
    # Counterexample: updating the payload digest and the unkeyed metadata hash
    # still cannot preserve the signature. This fixture is never written out.
    descriptor = patch_result['descriptors'][0]
    off = descriptor['digest_file_offset']
    patched[off:off + 32] = bytes.fromhex(descriptor['calculated_digest'])
    repaired = inspect_avb(patched, trusted_key)
    off = repaired['auth_hash_file_offset']
    patched[off:off + 32] = bytes.fromhex(repaired['calculated_vbmeta_digest'])
    repaired = inspect_avb(patched, trusted_key)
    require(repaired['descriptors'][0]['digest_matches'] and repaired['vbmeta_hash_valid']
            and not repaired['rsa_signature_valid'], 'Expected signature failure after digest repair')
    sbl = images['vela_sbl.bin']
    base = 0x60001000
    for address, expected in {
        0x60065CEE: '68b3',  # policy disabled: return without verification
        0x60065D48: 'fee7',  # verification failure: self-loop
        0x6001CEDC: '052b',  # qualifying abnormal resets > 5
        0x6001CEE0: '0223',  # change boot state
        0x60068282: '03f00603',  # button mask 6, not a known user-button recipe
    }.items():
        want = bytes.fromhex(expected)
        require(sbl[address-base:address-base+len(want)] == want, f'Instruction mismatch {address:#x}')
    for name, data in images.items():
        require((IMAGE_DIR / name).read_bytes() == data, f'Input changed: {name}')
    report = {
        'date': '2026-12-09', 'scope': 'offline bytes, public-key arithmetic and static disassembly only',
        'emulator_run': False, 'watch_io': False, 'modified_image_written': False,
        'archive': archive_info, 'image_hashes': {n: sha(b) for n,b in images.items()},
        'sbl_and_backup_identical': (IMAGE_DIR / 'vela_sbl_bak.bin').read_bytes() == sbl,
        'stock_avb': results, 'candidate_payload_only': patch_result,
        'candidate_with_unkeyed_hashes_recalculated_in_memory': repaired,
        'extracted_files': extracted,
        'conclusions': {
            'candidate_breaks_signed_payload_hash': True,
            'checksum_recalculation_preserves_signature': False,
            'live_verification_policy_known': False,
            'verification_enabled_failure_can_halt_boot': True,
            'factory_fallback_static_lead': 'xr_bl changes resetcause_flag after >5 qualifying abnormal resets; not device-verified',
            'verified_user_recovery_procedure': False,
        },
    }
    (ROOT / 'analysis/ap-acceptance-recovery-audit.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Stock AP, factory AP and OTA: RSA signature, trusted key and payload hashes valid.')
    print('80-byte candidate breaks AP payload hash; unkeyed hash repair breaks RSA signature.')
    print('SBL policy/failure-loop/reset-counter instructions pinned. Live recovery remains unverified.')
    print('No emulator, firmware execution, watch I/O or modified image output.')


if __name__ == '__main__':
    main()
