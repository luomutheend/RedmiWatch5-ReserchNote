# Sensor access on stock o65m 3.110.078

Investigated 2026-12-09. Static firmware evidence only; nothing here has been
executed on the watch. AP SHA-256:
`5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400`.

Follow-up: [Quick App bridge analysis](QUICKAPP-BRIDGE.md) decodes loadLibrary
and establishes its WeChat-only uncached branch. That supersedes the unresolved
loadLibrary interpretation in section 3 below. A diagnostic RPK is now built;
there is still no verified native reader launch from a retail app.

Further follow-up: [exact health/sensor interface analysis](HEALTH-SENSOR-INTERFACES.md)
now traces this firmware's native method tables. It supersedes the upstream-only
comparison in section 3 and clarifies why `sensor_hbeat` is not an established
beat-interval stream. It also separates Notify's motion test from factory capture.

## Finding

Lua is not essential. The firmware already contains native loading and raw
sensor infrastructure. The remaining obstacle is an accessible way to invoke
it on a retail watch. No installable stock-firmware solution has been verified.
Keep the HRV calculation on the watch as the final objective; phone extraction
is useful as an intermediate sensor-validation step only.

## 1. Small native reader, then Canopus

The existing `insmod` command and native loader are documented in
[LOADING-OPTIONS.md](LOADING-OPTIONS.md). A reachable NSH shell could run a
standalone native reader without Lua or the full Canopus manager. Canopus's
current Lua installer provides filesystem/shell execution and UI integration;
simply converting its code to JavaScript would not supply those privileges.

New exact-firmware evidence:

| Item | Address | Meaning |
| --- | --- | --- |
| `uorb_listener` builtin table | `0x61180A70` | Entry `0x608D24E1`, priority 100, stack 4096 |
| `sensor_ppgq` metadata | `0x612130B0` | Record size 40, print callback `0x608D32BD` |
| `sensor_hbeat` metadata | `0x61212BC8` | Record size 16, print callback `0x608D2E79` |

The PPG record has a timestamp, four PPG channels, current and four gain fields.
The sensor_hbeat name does not establish RR intervals, their units, or a live
publisher. The earlier target evidence file's references to accessing raw device
nodes through `ctx->fs` are not an approved interface: the current experimental
adapter correctly uses native open/read/close, not Canopus filesystem handles.

After obtaining a verified watch NSH session, the first diagnostic can use the
existing listener rather than load any custom module. The following are watch
shell commands, **not Android shell commands or Notify firmware uploads**:

```text
uorb_listener -h
uorb_listener -l
uorb_listener sensor_ppgq -n 8 -t 3
```

The firmware's own extracted help is in `uorb-listener-help.txt`. `-t` is a
no-message wait timeout, not a proven wall-clock deadline. Use Ctrl+C if needed.
Subscriptions may activate the optical sensor. A few printed records establish
availability/format only; console logging is not a validated lossless HRV
recording mechanism. Do not specify unverified rates or sensor-control ioctls.

Only after confirming availability should a native probe collect a bounded
recording and verify timestamp units, cadence, channel choice, gain changes and
dropped samples. Then use the existing on-watch PRV engine. Full Canopus adds
UI-thread ownership, lifecycle and background/power validation beyond this probe.

## 2. Built-in capture service: additional raw-data lead

| Item | Address | Evidence |
| --- | --- | --- |
| `miwear_capture_service` builtin | `0x61180728` | Entry `0x6091EA1D`, priority 100, stack 8192 |
| Conditional startup routine | `0x6090256C` | Reads `persist.system_mode`, parses it, tests low byte equals 1, checks a started flag, invokes command below |
| Startup command string | `0x61225B14` | `miwear_capture_service &`, literal reference at `0x609025B8` |
| Bluetooth client | `0x60919664` | Receive callback checks first byte against 10; wire meaning not established |
| Factory message diagnostic | `0x612318F8` | Decoder error explicitly refers to Factory messages |
| Capture directory | `0x6122FCEC` | `/data/fitness/capture` |
| Raw PPG CSV header | `0x612309AC` | Event time, four PPG values, current and gains |
| Algorithm CSV header | `0x61230B58` | PPG plus motion/algorithm quality fields |

The entry constructs a capture manager, Bluetooth client and other service
objects. Logs describe start/stop/configuration, file synchronization and send
acknowledgements. This is stronger evidence than a single orphan PPG string.
It still does not establish a working phone command or access from normal mode.

Do not infer a mode-switch recipe from the equality check. Changing the system
mode can affect other startup branches, including ADB. Its full effects,
restoration path, authentication and retail reachability remain unverified.
Likewise the byte 10 in a callback is not a complete Bluetooth packet format.
No guessed packets were sent and no property was changed.

This route could obtain reference recordings without custom firmware if a
supported capture activation/control path is established. It does not itself
install an HRV app or prove continuous on-watch computation.

## 3. Quick App bridge: unresolved, not a normal file read

Upstream `service.health` maps HEART_RATE to `algo_heartrate` (BPM/report time),
not raw PPG. Upstream `system.sensor` lists motion/environment sensors and no
raw PPG entry in its reviewed implementation. Arbitrary type integers should
not be treated as an interface to arbitrary native uORB topics.

For `system.file`, upstream `file_impl.cpp` lines 662 onward turn slash-prefixed
read paths into app-resource paths. Therefore a requested `/dev/uorb/...` path
is not evidence of opening the actual NuttX device. This agrees with Xiaomi's
[documented file organization](https://iot.mi.com/vela/quickapp/en/guide/framework/project-structure.html).
The reviewed upstream source is a comparison, not proof that this proprietary
firmware has the identical implementation.

The AP contains a `loadLibrary` name near `WECHAT_APP` in structured JS data.
It is not yet traced to an arbitrary native library loader. The official
[Quick App repository](https://github.com/open-vela/frameworks_runtimes_quickapp/blob/58af216ec93b13f572aacb3e41b8e39a130056bf/README_en.md)
states that core modules are prebuilt libraries; its public shell code does not
settle that implementation. A method name or successful RPK install alone is
not evidence of native execution. A metadata-only RPK probe could report
available methods, but would not prove that they grant raw access.

## 4. Startup and firmware modification

The extracted `rcS.txt` mounts the resource partitions, runs the modem WASM
program, and starts the health/algorithm services. It does not include an
obvious user-provided startup script. These scripts are embedded in the AP
image. Patching the Quick App resource partition does not patch that startup
script. The supplied Mod_App archive changes only `vela_quickapp.bin`.

WAMR presence offers another execution format, not an initial privilege or
sensor-access mechanism. Adding Lua similarly still needs an execution path.
AP firmware patching is a fallback research direction, with image acceptance
and recovery unverified; no flashable AP modification was created.

## Next decision and verification

First establish whether the retail watch exposes debugging or a supported
sensor capture control. If a shell is available, inspect the existing listener
before building a loader. If only normal RPK installation is available, continue
the native bridge investigation; there is currently no verified RPK-to-native
entry point. If neither is exposed, further reverse engineering or hardware
debug access is required. Notify's OTA upload capability alone does not resolve
this limitation.

Reproduce the structured evidence with `python3 scripts/audit_o65m_runtime.py`.
Disassembly slices can be regenerated with `scripts/disassemble_o65m.py` using
the addresses and lengths in `analysis/disassembly/README.md`.
Source comparisons are stored under `analysis/upstream/`:
feature commit `e20440fe7d970609bd3f02e9335b1a85e4fcb148`, Quick App commit
`58af216ec93b13f572aacb3e41b8e39a130056bf`. No device verification is claimed.
