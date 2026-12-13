# Can native PPG capture run without a factory-mode switch?

Investigated 2026-12-09 on the supplied o65m 3.110.078 AP. This is static
analysis, not a successful watch capture. No Bluetooth commands, mode changes,
firmware edits or installations were performed during this investigation.

Follow-up: [Quick App launch investigation and USER-mode startup candidate](QUICKAPP-CAPTURE-STARTUP.md)
traces the native UI registry route and provides an offline 80-byte startup
candidate with instruction emulation. The original AP and watch remain unchanged.

## Finding

There is a credible distinction between **starting the capture service** and
**changing the global system mode**. The reviewed service entry and recording
dispatcher do not themselves contain the boot-time mode comparison. Direct
native launch is therefore a candidate for testing while preserving USER mode.
It is not yet a verified normal-mode solution: no accessible native launcher
has been established, and downstream sensor/transport behavior needs device
validation.

An ordinary RPK install or a sensor-capture Bluetooth request is not currently
shown to start the dormant service. A native shell/execution route, or a
carefully scoped AP startup change, remains necessary on the known path.

## Startup and listener dependency

1. Boot initialization at `0x60B4D010` calls `0x6090256C` at `0x60B4D032`.
2. That routine reads `persist.system_mode`, parses it, stores its low byte
   in the cached-mode byte `0x61B80701`, and starts capture only when it equals
   1. The firmware's own diagnostic names the values 0 USER, 1 USER_DEBUG,
   and 2 ENG. Do not conflate these values with recording modes below.
3. It checks a separate started flag at `0x61B80700`, then invokes
   `miwear_capture_service &`.
4. The builtin entry at `0x6091EA1C` constructs the manager, Bluetooth client,
   capture service and event processor, and starts the manager.
5. Bluetooth-client initialization at `0x60919620` registers callback
   `0x60919664` through `0x60EA24D4`. This initialization belongs to the
   already-created service; the reviewed receive path is not a launcher.

The scan found one candidate direct call to the startup gate (the boot call),
one aligned reference to the launch string, and one aligned pointer to the
builtin entry (the builtin table). The client/service constructors also have
their reviewed direct callers in the service entry. This is useful negative
evidence, but does not exhaust indirect calls, constructed strings or other
firmware images.

### Why a branch-only patch is incomplete

At `0x609025A8`, the routine writes **r4**, still holding the mode value, into
the started flag. The original mode-1 branch naturally writes 1. Merely changing
the condition to admit USER=0 would launch the service but leave that flag 0.
A correct normal-mode startup change must preserve the cached USER mode and
set the separate started flag correctly, while handling launch failure. No
AP patch or flashable package was generated in this initial investigation;
the linked follow-up now supplies an offline routine candidate. Image
acceptance and recovery are still unverified.

## Command routing: a correction to the old 0x0A lead

The byte 10 checked by `0x60919664` is an **internal MIWEAR_PB transport tag**.
The receive decoder at `0x6091E3C4` checks the same tag; its exact diagnostic
at `0x612318CC` says the received message is not MIWEAR_PB when it differs.
It is not a standalone command to enable capture.

The decoder reads the protobuf payload through descriptor `0x619A26F4`.
The next dispatcher, `0x6091E210`, checks the decoded command ID:

* 10: capture control; the state field selects start, stop, sync or configure.
* 11: capture confirmation.

The pinned public [`wear.proto`](upstream/astro-wear.proto) defines the outer
Factory category as type 13, payload field 15; [`wear_factory.proto`](upstream/astro-wear_factory.proto)
defines capture ID 10 and confirmation ID 11. These are compatible with the
reviewed dispatch, but are not a device-tested packet recipe.

The mode-switch callback is separate, at `0x60B4FE04`: it handles mode changes,
updates cached/persistent state and requests a reboot on its normal change
path. Capture commands do not inherently mean invoking that callback. The
remaining problem is reaching a running capture service without that switch.

## PPG mapping and recording modes

The base-sensor accessor at `0x6091F034` subtracts 10 from its capture type,
bounds-checks against 22, and indexes the topic table at `0x61232024`.

**Capture type 27 selects metadata `0x612130B0`, `sensor_ppgq`.**
The worker-factory jump table selects case `0x6091D7BC`, which installs the
base-sensor worker and stores type 27. Its diagnostic calls this `ppg green
fixed`. This is a statically recovered type-to-topic mapping, not proof of
sample cadence, channel wavelength, valid gain configuration or a live stream.
Several other PPG cases map to `sensor_ppgd` instances.

Recording start at `0x6091C368` distinguishes request modes 1, 2 and 3.
The upstream schema names these online, offline and realtime capture.
The mode-3 branch skips the directory-creation path, creates selected workers
and initializes them. This makes it a memory/transport capture lead; it does
not prove usable live PPG delivery or unrestricted sensor rates.

The START event (`0x6091E730`) also checks presence flags corresponding to
timestamp, metadata and sensor-list fields before starting; an incomplete
request takes its error path. An empty/minimal protobuf is not a validated test.

## Settings are not an independent launch route

`CaptureSetEvent` at `0x6091E638` reads `setting_info`, extracts a six-bit
opcode and dispatches opcode 3 to `parse_open_app` (`0x6091E584`). That
handler checks a record tag and compares the supplied app name against
`cap_blood_press` before publishing an activity-manager request. It is not an
arbitrary shell/builtin launcher. It is also downstream of the running capture
service, so it cannot solve the initial startup problem through this path.

These parsers include length/presence assumptions that are not fully audited.
No guessed settings, sensor rates or malformed requests were sent.

## What remains to establish

The next decisive milestone is a **native execution route while USER mode stays
unchanged**. If available, first inspect the task list to avoid launching a
duplicate service, then validate a bounded capture with clean stop behavior.
A startup patch is a separate possible route, requiring verified firmware
acceptance/recovery and a review of sensor coexistence with normal health
tracking. A live capture alone would validate acquisition; watch-side HRV
still needs a local sample interface and reliable lifecycle handling.

The startup and recording routines reviewed here contain no demonstrated
additional global-mode gate, but this is not proof about every driver, helper,
IPC path or sensor-side firmware. Current evidence supports further work on
direct native launch; it does not justify claiming normal-mode capture enabled.

## Reproduction

Run `python3 scripts/audit_capture_normal_mode.py`. It verifies the original
AP SHA-256, key instructions, separate flags, branch candidates and PPG topic
mapping, then writes `capture-normal-mode-audit.json`. The script has no device
I/O or firmware mutation. Reviewed disassembly slices and reproduction ranges
are listed in [disassembly/README.md](disassembly/README.md).

The external protocol files are pinned to AstroBox-NG-Module-Pb commit
`03a92010056dd41af114f6f46fd612104b27bd7b` and are comparison sources, not proof
that all fields or behaviors are supported by this watch.
