# Quick App launch investigation and USER-mode startup candidate

Investigated 2026-12-09, REDMI Watch 5 eSIM / o65m, supplied firmware 3.110.078.

**Acceptance follow-up:** [AP patch acceptance and recovery](AP-PATCH-ACCEPTANCE-RECOVERY.md)
confirms that this candidate breaks the AP's signed AVB payload hash. The SBL
has a conditional verification failure loop; live security state and a usable
recovery procedure remain unverified. Keep this candidate offline.

**No working Quick App-only launcher was found.** The reviewed `native://`
bridge dispatches registered native UI applications. The capture service is a
shell builtin, and the inspected route does not fall back to the shell. This
is a conclusion about the traced route, not proof that every possible firmware
interface or dynamically registered alias has been excluded.

An **80-byte offline AP startup replacement** has been built and tested in an
ARM emulator with simulated OS calls. It admits USER=0 alongside USER_DEBUG=1,
preserves the cached USER mode, and sets a separate started flag after a zero
command status. It has not been installed or tested on the watch. No modified
AP image or OTA package was generated.

## Where the Quick App bridge actually goes

| Stage | Firmware evidence | Meaning |
| --- | --- | --- |
| JS native method | `jumpApp` table `0x618743E8`, handler `0x60D58B54` | Receives two strings, recognizes `native://`, forwards app name and parameters. |
| Deferred launcher | `0x60A4A218` | Copies strings into two 256-byte buffers and queues a navigation event. |
| Event handler | `0x60A49D68` | Builds a navigation request containing name and parameters, with zero numeric app ID. |
| Native navigation | Table `0x61A7CB30 + 8` points to `0x60EA6540` | Resolves the requested name to a registered UI target. |
| App lookup | `[0x61A7D770 + 0x18] + 0x54` points to `0x60F031D4` | Splits app/page names on `/` and `?`, then searches registry maps through `0x60EA2D50`. |
| Missing target | `0x60EA658E` | Logs `Invalid Operation: action has no target app`; does not invoke the shell. |
| Capture executable | Builtin table `0x61180728`, entry `0x6091EA1D` | Separate shell builtin named `miwear_capture_service`, priority 100, stack 8192. |

The exact capture executable-name string has one aligned pointer reference in
the AP: its shell builtin entry. No UI registration for that name was found.
The registry itself is initialized at runtime, so this scan is not a complete
registry dump. The existing capture settings handler's `cap_blood_press`
special case also does not bootstrap capture: it is reached only after the
capture service has received a command. See [the earlier capture analysis](CAPTURE-NORMAL-MODE.md).

The `jumpApp` return value is misleading for probing: its reviewed string-input
path produces a true JS value even after a bad URI, and does not propagate the
asynchronous navigation result. Seeing `true` from a Quick App would therefore
not establish that capture started. A successful ordinary UI navigation also
would not demonstrate shell execution.

Xiaomi's [public router documentation](https://iot.mi.com/vela/quickapp/en/features/basic/router.html)
describes page navigation and URI handling; it does not establish a service
execution API for this firmware. The findings above come from this AP's
disassembly, not an assumption that current documentation matches 3.110.078.
The previously reviewed `loadLibrary` and health/sensor wrappers likewise do
not provide a demonstrated arbitrary native loader or raw PPG subscription.

## Exact startup change

The existing boot caller at `0x60B4D032` already invokes the capture startup
routine at `0x6090256C`. Its original condition permits only cached mode 1.
There is no need to introduce a new boot hook or relocate neighboring code.

| Item | Value |
| --- | --- |
| Input | `fwbins/unpacked/vela_ap.bin` only |
| SHA-256 | `5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400` |
| Image base | `0x605C0000` |
| Replacement address | `0x6090256C` |
| File offset | `0x34256C` |
| Replacement extent | 80 bytes, ending before `0x609025BC` |
| Actual changed bytes | 61; the existing 16-byte literal pool is unchanged |
| Persistent property | `persist.system_mode`, read only |
| Cached mode | Byte `0x61B80701` |
| Separate started flag | Byte `0x61B80700` |

Proposed behavior, expressed as pseudocode:

```c
char value[8] = {0};
if (property_get("persist.system_mode", value, NULL) < 0)
    return;
uint8_t mode = (uint8_t)atoi(value);  // original parsing behavior
cached_mode = mode;
if (mode > 1 || started_flag != 0)
    return;
if (system("miwear_capture_service &") == 0)
    started_flag = 1;
```

Simply allowing mode 0 through the original branch is insufficient: the
original code writes the mode value itself into the started flag, leaving it
zero for USER. This replacement separates the two values and also avoids
setting the flag on a nonzero command status. It performs no property write,
mode switch, reboot, or change to ADB initialization.

The routine saves r4/LR and allocates eight bytes for the original property
buffer. Its external calls keep the stack aligned to eight bytes. r4–r11 and
the incoming stack pointer are preserved. The reviewed next boot function
overwrites r0 before using it, so it does not consume this routine's incidental
return value. No new code cave, trampoline, driver, or JS feature is added.

This is a service startup change, not a PPG recording request or a Quick App
data bridge. The type-27 `sensor_ppgq` capture path still needs a valid start
request and device validation. To compute HRV within a Quick App, a reachable
local transport or a narrowly defined native sample API would additionally be
needed; this patch alone does not supply one.

## What was verified

The builder pins the complete original AP hash and exact original 80 bytes,
links at the original address, enforces the 80-byte size, checks unchanged
literal addresses, and verifies in-memory reversal to the original AP.
It writes only the small candidate, ELF, disassembly and manifest.

Unicorn 2.1.4 executed the **actual original and replacement Thumb instructions**
in 25 scenarios. The three OS functions (`property_get`, integer parser and
shell command runner) were intercepted with test doubles. Tests covered:

* Original USER rejection and USER_DEBUG launch as baselines.
* Candidate USER and USER_DEBUG success; other mode values skipped.
* Missing property, existing started flag, and repeated invocation.
* Negative and positive nonzero command status leaving the flag clear.
* Preserved r4–r11 and stack pointer, aligned external calls, expected command
  and property arguments, and writes restricted to stack plus the two state bytes.
* Deliberate clobbering of caller-saved registers by test doubles.
* Inherited integer/low-byte parsing edge cases.

These tests verify this routine's control flow, not firmware helper behavior,
boot success, service readiness, Bluetooth delivery, or real sensors.

## Remaining limitations before any device installation

The command ends in `&`. The reviewed runner spawns a shell and waits for its
status, so zero means the shell dispatch succeeded; it cannot prove the
background service stayed alive. A ready acknowledgement would be stronger
than this flag. The flag also does not detect a service started through some
other route or provide an automatic retry after a failed boot-time launch.

The original parser truncates to a byte and accepts malformed strings as zero.
That behavior is retained: empty/bad text or 256 can now qualify as USER=0.
The candidate assumes the firmware maintains its normal numeric property.
A production design should consider strict validation rather than silently
reinterpreting corrupted mode data.

Image verification/signing requirements and a usable recovery path have not
been established. The addresses apply only to the pinned `vela_ap.bin`, not
`vela_ap_f.bin`. An ordinary RPK install is not evidence that modified AP code
will be accepted. No claim is made that Notify can safely install this change.

Once startup is verified on hardware, the next milestones are a confirmed
capture listener in USER mode, a short capture with a clean stop, PPG timestamp
and sample-rate validation, and coexistence with normal health tracking. Only
then can the sample stream support a credible watch-side HRV implementation.

## Reproduce and inspect

```sh
python3 scripts/audit_quickapp_native_launch.py
python3 scripts/build_capture_startup_candidate.py
# Run in a Python environment containing unicorn==2.1.4:
python scripts/test_capture_startup_candidate.py
```

Two initial restricted-process attempts crashed Python on this Mac, producing
`Python-2026-12-09-110037.ips` and `Python-2026-12-09-110054.ips`. The reports
identify `EXC_BAD_INSTRUCTION / SIGILL` in `libunicorn.2.dylib`, with the stack
`init_cache_info -> machine_initialize -> uc_init_engine -> uc_mem_map`.
This happened during emulator initialization, before execution of the candidate.
The precise cause of the illegal instruction is not established; attributing it
specifically to JIT memory-allocation restrictions was premature.

The later run outside that restriction completed all 25 scenarios. The earlier
crashes remain relevant host compatibility failures, despite the successful
run. No further emulator runs were made while investigating the user's crash
notification. Ordinary Python commands continued working. These reports show
application crashes, not evidence of Python file corruption or a kernel panic.
Unicorn was installed only in `/private/tmp/o65m-capture-emulator`, not into the
global Python environment. The harness performs no network, Bluetooth or watch
operations. Avoid rerunning it on this Mac until the compatibility issue has
been investigated.

* [Assembly source](patches/capture-user-startup/startup.S)
* [Linker layout](patches/capture-user-startup/link.ld)
* [Disassembly](patches/capture-user-startup/disassembly.txt)
* [Manifest and exact original/replacement bytes](patches/capture-user-startup/manifest.json)
* [25 emulation results](patches/capture-user-startup/emulation-results.json)
* [Quick App route audit](quickapp-native-launch-audit.json)
* [Disassembly reproduction ranges](disassembly/README.md)
