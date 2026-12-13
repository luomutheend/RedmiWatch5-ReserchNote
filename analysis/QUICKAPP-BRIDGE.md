# Quick App native bridge on o65m 3.110.078

Checked 2026-12-09. User reports no developer or sensor collection option in
Settings. The user has now installed and run Bridge Probe; manual results below.
Native sensor-reader execution remains unverified.

## User-reported on-watch results (2026-12-09)

The user reports the Run check screen shows:

```text
system.app: object
getInfo: function
terminate: function
loadLibrary: function
canIUse: function
Missing library result: null
global aiot: undefined
aiot.features: undefined
```

This establishes that the app runs and exposes `system.app`, and corroborates
the static result for the deliberately nonexistent library name. The null result
alone is not proof of the entire loadLibrary whitelist; that conclusion rests on
the firmware bytecode decoding below.

The global result has a measurement limitation: `ownValue` inspects only own
data properties and deliberately skips accessors and inherited properties. The
page also supplies an empty fallback object if `globalThis` is unavailable.
Therefore `undefined` does not distinguish absence from skipped access. The
`aiot.features` result follows from the failed parent lookup and is not a second
independent test of the feature registry. No raw PPG, beat intervals or native
execution were obtained. `canIUse` being callable does not establish that any
particular sensor capability is supported.

## Result

The firmware's `system.app.loadLibrary` is a wrapper around an existing WeChat
feature, not an arbitrary native library loader. It cannot load the current HRV
ELF or Canopus module by filename. Other native feature objects may be visible
to a Quick App, but no method to launch our reader has been demonstrated.

## Exact-firmware evidence

AP SHA-256:
`5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400`.

The embedded framework has an optimized QuickJS bytecode stream and serialized
atom state. Decoding only the string-record order is incorrect: there is a free
slot at atom ID 790. The slot map at `0x618A311C` has 2398 entries, with 1946
occupied slots corresponding to the string records at `0x618A5698`. Accounting
for the free slots gives:

| Atom ID | Name |
| --- | --- |
| 0x4ED | getInfo |
| 0x4F3 | loadLibrary |
| 0x4F4 | WECHAT_APP |
| 0x4F5 | init |
| 0x4F6 | wechat feature is not defined |

The enclosing framework object assigns constant-pool function 87 to
`loadLibrary`. The matching function record at `0x61894BAB` has one argument,
three closures, no constants and 90 bytes of code at `0x61894BCE–0x61894C28`.
Its 44 decoded instructions implement the following behavior (descriptive
pseudocode, not a new callable bridge):

```javascript
if (cache[name]) return cache[name];
if (name !== 'WECHAT_APP') return null;
const library = globalThis.aiot.features.wechat;
if (library) {
  if (library.init) library.init({package: context.packageName});
  cache[name] = library;
  return library;
}
reportError('wechat feature is not defined');
```

The cache lookup is not itself a file loader. This function contains no path,
ELF, dlopen, shell or insmod call. The bundled stock WeChat RPK independently
corroborates the intended API: its JS calls `loadLibrary("WECHAT_APP")` and then
uses `js_regist_task_callback`. We did not initialize or call that feature.

Reproduce with `python3 scripts/audit_quickapp_bridge.py`. Outputs are
`quickapp-bridge-audit.json` and `disassembly/quickapp-loadLibrary.txt`.
The opcode definitions come from openvela QuickJS commit
`9ece730abe5168f298e024ddb0215b1a4713816d`, with non-bignum short opcodes. The
reader checks the AP hash, atom counts, key name mappings, function header,
code length and complete instruction boundary. This is static decoding, not
execution or device validation.

## Direct native file feature

The exact AP native `__file_load` routine starts at `0x60D5E8C0`. It obtains an
app/package value, checks for a slash-prefixed path and read operation, and
formats the path using `/data/quickapp` and `%s/app/%s%s` at `0x60D5EA22`.
Other paths pass through conversion routine `0x60D5A068`. Thus the ordinary
slash-prefixed read case is restricted at the native layer too; bypassing only
the JavaScript wrapper does not turn `/dev/uorb/...` into a raw sensor open.
This is not an exhaustive security audit of every URI form.

The ordinary JS module loader slice at `0x60DA3B40` shows module search, file
loading and JS evaluation/JSON wrapping. It is not evidence of an RPK ELF
loader. Further dispatch paths have not been exhaustively audited.

The stock resource partition's `framework-patches/config.json` maps WeChat
page and emoji replacements. That patch mechanism is not a demonstrated
native loader or a general permission grant.

## Device probe prepared

`bridge_probe/dist/org.local.hrvbridgeprobe.release.0.1.0.rpk` is a locally
signed Quick App diagnostic, not firmware or an HRV app. Its own package ID is
`org.local.hrvbridgeprobe`; it does not impersonate a system app.

On a button press it makes one nonexistent-name loadLibrary request and
reports method names/types from the app and selected global/native objects.
It does not read getters, invoke native feature methods, access device files,
initialize WeChat, change properties, collect health records or use networking.
Method visibility does not prove the method is authorized or useful.

Expected result: `Missing library result: null`. If `aiot.features` is visible,
its names and the reported file/process/sensor method names will help select a
specific next experiment. Null/undefined global metadata can also mean access
through an accessor was deliberately skipped, not necessarily absence.

Validation: official aiot-toolkit 2.0.5 release build completed; ZIP/manifest
and payload inspection passed; host checks verified the negative-name request,
missing/throwing API behavior, and that native methods/accessors were not called.
No watch/emulator install, rendering, or sensor behavior is claimed. Retail
installation acceptance remains unknown. Do not flash Mod_App solely to install
this probe if stock installation is rejected; first retain the error details.

## Implication for HRV

### Direct host connection prototype (2026-12-09)

Live follow-up: user supplied locally saved credentials and enabled pairing.
The MAC matched the watch listed by macOS. BLE V2 (005E/005F) connected and
completed HMAC verification plus explicit positive AUTH_CONFIRM twice. The
watch then disconnected on the first encrypted device-info query (type 2,
subtype 2), including after changing initial requests to run sequentially.
Classic SDP timed out; an explicit Classic channel-5 experiment was cancelled
without a confirmed channel open. Neither an app list nor a probe report was
received. These results establish working authentication, not working app
debugging or sensor access. The client now supports `--ble` and handles pending
response rejection on disconnect without an unhandled exception. User reports
the RPK installed; its displayed companion-connection label is not itself proof
of a Mac session.

An experimental macOS SPP client and Bridge Probe 0.2 now implement direct
authentication, device/app queries, probe installation/launch, and a fixed
interconnect request/report exchange. See [direct client notes](../direct_debug/README.md).
Native compilation, simulated connection/operation scenarios, watch
request/chunking checks and RPK archive validation passed. See the live follow-up
above for subsequent BLE authentication results. App-message delivery and sensor
access remain unverified. This is an app diagnostic channel, not access to the native
shell/debugger. Auth credentials are intentionally absent from chat and source.

### Device feedback: installation rejected (2026-12-09)

Follow-up: user identifies Notify for Xiaomi (reported latest; numeric version
not supplied), message “no space.” Attempts to uninstall preinstalled apps do
not remove them from the list. A six-game-removal resource variant has now been
prepared offline; see [artifact notes](../firmware_probe_room/README.md). This
is preparation only, with no flash/reset/device verification. App-index count
falls from 21 to 15; successful probe installation remains unproven.

The user attempted installation and reports error `-1`, plus inability to
uninstall watch apps. The Android installer/version, failure stage and affected
app names are not yet known. The probe has therefore **not run on the watch**.
Do not map `-1` to a specific firmware error without installer/protocol logs.
ZIP integrity and the packaged manifest were rechecked successfully (8651-byte
RPK); this does not validate retail signature/format acceptance.

Additional exact-AP string evidence (not traced control flow):

- `0x6126AAB0`: `The app can't be uninstalled %s`
- `0x6126B5CB`: record containing `Not uninstallable`
- `0x618C07B8`: `execute fully uninstall, should remove app...`
- `0x618C07F8`: `execute fake uninstall, skip remove app...`
- `0x612B3A14`: `/data/app/system/uninstall_app.db`

These support differentiated removal behavior, not a blanket absence of
uninstall support. They do not identify which branch the user's apps take.
The stock ROMFS inventory also contains bundled RPKs, including multiple
versions of some packages; file count is not installed application count.

The eSIM firmware modification author's [February follow-up](https://www.luming.cool/posts/2026/02/redmi-watch-5-esim-quickapp-limit-crack-continue/)
reports installation stopping at roughly 18–19 added apps even with small
packages, revising an earlier partition-capacity explanation to an app-count
limit. The [updated project thread](https://www.bandbbs.cn/threads/24021/)
describes a 20-app limit. These are community observations, not independent
verification of this user's exact rejection. The follow-up strikes out its
AI-generated instruction-patching explanations; do not reuse those as evidence.

Next discriminator: exact installer/version and failure stage, plus whether an
independently known-compatible eSIM RPK can install through the same route.
If that works, investigate this probe's packaging; if it also fails, prioritize
installer/firmware admission constraints. No reset, downgrade or flash has been
performed or established as necessary from error `-1` alone. Freeing app slots
would still not establish a raw-sensor bridge.

There is no demonstrated Quick App route to start the native reader yet.
The easy `loadLibrary("reader.so")` proposal is ruled out by the decoded
function. The remaining app-only research direction is a specific exposed
native capability or a separately established runtime flaw; neither should be
described as a working Canopus replacement. Raw PPG acquisition, pulse-interval
validation and continuous on-watch computation still require separate proof.
