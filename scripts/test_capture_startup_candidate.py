#!/usr/bin/env python3
"""Execute original and replacement Thumb instructions with stubbed OS calls.

Requires unicorn==2.1.4 in an isolated Python environment. This is NOT a watch
or firmware-service emulator: property_get, atoi and system are test doubles.
No Bluetooth or device I/O. Run build_capture_startup_candidate.py first.
"""
import json
import re

import unicorn
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn import UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
    UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)
from build_capture_startup_candidate import (
    BASE, EXPECTED_AP, IMAGE_DIR, OFFSET, ORIGINAL, OUTPUT, SIZE, START, require, sha,
)

FLAG = 0x61B80700
MODE = FLAG + 1
STACK = 0x20000000
INITIAL_SP = STACK + 0x8000
RETURN = STACK + 0xF000
SAVED = [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
         UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11]
CALLS = {0x6116EF34: 'property_get', 0x60601C98: 'parse_integer', 0x608D0B0C: 'run_command'}


def emulate(data, code, prop='0', flag=0, cached=99, status=0, repeat=1):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(BASE, (len(data) + 4095) & ~4095)
    uc.mem_write(BASE, data)
    uc.mem_write(START, code)
    uc.mem_protect(BASE, (len(data) + 4095) & ~4095, UC_PROT_READ | UC_PROT_EXEC)
    uc.mem_map(0x61B80000, 0x1000)
    uc.mem_map(STACK, 0x10000)
    uc.mem_write(FLAG, bytes([flag, cached]))
    uc.mem_write(RETURN, b'\x00\xbe')
    counts = dict.fromkeys(CALLS.values(), 0)
    writes = []
    terminated = False
    parsed_match = re.match(r'\s*([+-]?\d+)', prop or '')
    parsed = int(parsed_match[1]) if parsed_match else 0

    def string(address):
        return bytes(uc.mem_read(address, 64)).split(b'\0', 1)[0].decode('ascii')

    def on_write(_uc, _access, address, size, value, _context):
        require((STACK <= address < INITIAL_SP and address + size <= INITIAL_SP)
                or (address in (FLAG, MODE) and size == 1),
                f'Unexpected write: {address:#x}, {size}')
        if address in (FLAG, MODE):
            writes.append({'address': hex(address), 'value': value})

    def on_code(_uc, address, _size, _context):
        nonlocal terminated
        if address == RETURN:
            terminated = True
            uc.emu_stop()
            return
        if address not in CALLS:
            require(START <= address < START + 64, f'Unexpected execution: {address:#x}')
            return
        require(uc.reg_read(UC_ARM_REG_SP) % 8 == 0, 'Misaligned stack at call')
        name = CALLS[address]
        counts[name] += 1
        if name == 'property_get':
            require(string(uc.reg_read(UC_ARM_REG_R0)) == 'persist.system_mode', 'Wrong property')
            require(uc.reg_read(UC_ARM_REG_R2) == 0, 'Default property argument changed')
            destination = uc.reg_read(UC_ARM_REG_R1)
            require(bytes(uc.mem_read(destination, 8)) == b'\0' * 8, 'Buffer not zeroed')
            if prop is not None:
                require(len(prop.encode()) < 8, 'Fixture exceeds original property buffer')
                uc.mem_write(destination, prop.encode() + b'\0')
            result = -1 if prop is None else len(prop)
        elif name == 'parse_integer':
            require(string(uc.reg_read(UC_ARM_REG_R0)) == prop, 'Wrong parse buffer')
            result = parsed
        else:
            require(string(uc.reg_read(UC_ARM_REG_R0)) == 'miwear_capture_service &', 'Wrong command')
            require(uc.mem_read(MODE, 1)[0] == parsed & 255, 'Cached mode not preserved')
            result = status
        # Deliberately clobber caller-saved registers: catches reliance on OS helpers
        # preserving r1-r3/r12. Callee-saved r4-r11 follow the normal ARM ABI.
        for register in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12):
            uc.reg_write(register, 0xA5A5A5A5)
        uc.reg_write(UC_ARM_REG_R0, result & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.hook_add(UC_HOOK_MEM_WRITE, on_write)
    seeds = {reg: 0x44110000 + index * 0x111 for index, reg in enumerate(SAVED)}
    for _ in range(repeat):
        terminated = False
        for reg, value in seeds.items():
            uc.reg_write(reg, value)
        uc.reg_write(UC_ARM_REG_SP, INITIAL_SP)
        uc.reg_write(UC_ARM_REG_LR, RETURN | 1)
        uc.emu_start(START | 1, RETURN + 2, count=200)
        require(terminated, 'Did not return within instruction limit')
        require(uc.reg_read(UC_ARM_REG_SP) == INITIAL_SP, 'Stack not restored')
        for reg, value in seeds.items():
            require(uc.reg_read(reg) == value, f'Callee-saved register {reg} not restored')
    require(bytes(uc.mem_read(START, SIZE)) == code, 'Code changed during test')
    return {'calls': counts, 'started_flag': uc.mem_read(FLAG, 1)[0],
            'cached_mode': uc.mem_read(MODE, 1)[0], 'state_writes': writes,
            'callee_saved_registers_preserved': True, 'stack_restored': True,
            'call_stack_alignment_verified': True}


def main():
    data = (IMAGE_DIR / 'vela_ap.bin').read_bytes()
    require(sha(data) == EXPECTED_AP, 'Wrong firmware')
    require(data[OFFSET:OFFSET + SIZE] == ORIGINAL, 'Wrong original routine')
    candidate = (OUTPUT / 'candidate.bin').read_bytes()
    manifest = json.loads((OUTPUT / 'manifest.json').read_text())
    require(sha(candidate) == manifest['replacement_sha256'], 'Candidate hash mismatch')
    for name, expected in manifest['source_sha256'].items():
        require(sha((OUTPUT / name).read_bytes()) == expected, f'Stale build: {name}')
    tests = []

    def check(name, code=candidate, expected=(1, 1, 0), **kwargs):
        result = emulate(data, code, **kwargs)
        actual = result['calls']['run_command'], result['started_flag'], result['cached_mode']
        require(actual == expected, f'{name}: got {actual}, expected {expected}')
        tests.append({'name': name, 'input': kwargs, 'result': result, 'passed': True})

    check('original USER skips launch', code=ORIGINAL, expected=(0, 0, 0))
    check('original USER_DEBUG launches', code=ORIGINAL, prop='1', expected=(1, 1, 1))
    check('original launch failure still sets flag', code=ORIGINAL, prop='1', status=-1, expected=(1, 1, 1))
    check('USER launches without changing mode')
    check('USER_DEBUG remains supported', prop='1', expected=(1, 1, 1))
    for mode in ('2', '3', '4', '255', '-1'):
        check(f'mode {mode} skips launch', prop=mode, expected=(0, 0, int(mode) & 255))
    for mode in ('0', '1'):
        check(f'mode {mode} already started', prop=mode, flag=1, expected=(0, 1, int(mode)))
        check(f'mode {mode} repeated invocation', prop=mode, repeat=2, expected=(1, 1, int(mode)))
    check('nonzero started flag prevents duplicate', flag=7, expected=(0, 7, 0))
    check('property read failure leaves state intact', prop=None, expected=(0, 0, 99))
    check('property failure preserves existing flag', prop=None, flag=1, expected=(0, 1, 99))
    for status in (-1, 1, 256):
        check(f'command failure {status} leaves flag clear', status=status, expected=(1, 0, 0))
    # Document inherited atoi/low-byte behavior rather than pretending strict parsing.
    check('empty property inherits atoi zero', prop='')
    check('malformed property inherits atoi zero', prop='bad')
    check('256 inherits low byte zero', prop='256')
    check('257 inherits low byte one', prop='257', expected=(1, 1, 1))
    check('negative low byte remains legacy behavior', prop='-256')
    report = {
        'scope': 'Thumb routine only; three OS calls stubbed; no service or hardware execution',
        'emulator': f'unicorn {unicorn.__version__}', 'input_sha256': EXPECTED_AP,
        'candidate_sha256': sha(candidate), 'passed': len(tests), 'failed': 0,
        'tests': tests,
    }
    (OUTPUT / 'emulation-results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'{len(tests)} Thumb instruction scenarios passed; OS calls stubbed, watch untested.')


if __name__ == '__main__':
    main()
