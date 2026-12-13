# o65m 3.110.078: Lua verification and alternative loading routes

Checked 2026-12-08 against the supplied firmware. User confirms this exact
version is installed and Canopus is not installed. All watch execution remains
unverified. This report concerns feasibility; it is not a flashing procedure.

Follow-up 2026-12-09: [current-firmware sensor-access investigation](CURRENT-FIRMWARE-SENSOR-ACCESS.md)
adds verified static entries for `uorb_listener` and the native capture service,
its system-mode startup gate, and the limitations of Quick App file access.

## 1. Lua verification

The supplied image set is consistent with **no usable Lua watchface runtime**.
Scanning all 31 `.bin` files found none of these runtime signatures:
`Lua 5.`, `LuaJIT`, `lua_newstate`, `luaL_newstate`, `lua_pcall`, `lua_load`,
`luaopen_`, `luaL_load`, or the Lua bytecode magic. The AP instead contains
QuickJS, the WAMR WebAssembly runtime, and an `iwasm` built-in program.

This is evidence, not a mathematical proof that stripped, compressed, or
externally supplied Lua code cannot exist. Generic substrings are misleading:
there is a literal `lua` at `0x612DBF28`, but its reference belongs to a recursive
directory walker at `0x60B49D90` which skips that directory name. It does not
establish a functioning interpreter. Random instructions and media also contain
accidental short matches; those are not runtime evidence.

The local Canopus production installer watchfaces use Lua/LuaLVGL. There is no
o65m installer/bootstrap profile in this checkout. Accordingly, the ordinary
Lua installer cannot be treated as available for this watch. However, Lua is a
bootstrap mechanism, not an intrinsic requirement of the native HRV calculation
or of executing native modules.

The previous `.canopus` artifact is a compiled module package; it does not solve
the missing initial way to execute code on the watch.

## 2. Alternative loading routes

### A. Native shell / debugging access — strongest static evidence

This firmware has actual registered shell/native-program entries, not merely
unreferenced error messages:

| Item | Evidence |
| --- | --- |
| `insmod <file-path> <module-name>` | NSH command table at `0x611F6FCC`; handler `0x60820129` |
| Native module loader | Handler disassembly calls `0x605C36A8` |
| `lsmod` | NSH command table at `0x611F701C` |
| `exec <hex-address>` | NSH command table at `0x611F6F0C` |
| `adbd` | Built-in table at `0x611801E8`; entry `0x60824EF5` |
| `iwasm` | Built-in table at `0x611805D8`; entry `0x607D0201` |
| USB debugging device | `/dev/adb0` string at `0x61173548`; USB XR-ADB strings |
| Shell service | microADB shell-service source/log markers and `shell` string |
| Conditional daemon launch | `adbd &` at `0x61226498`, referenced at `0x60904CA8` |
| Mode-related control flow | `persist.system_mode` at `0x61225B00`, referenced by the same routine |

The property-related branch and command string were inspected in Thumb
instructions. That does **not** prove a retail-accessible toggle exists, that
any particular mode value is appropriate, or that a normal charging cable
carries data. Do not guess a factory-mode/property change from this evidence.

If a usable NSH/debug connection is established, it can provide the initial
native execution path without Lua. Then we can validate Canopus startup on the
correct UI owner, or adapt the existing HRV core into a standalone native or
WASM program. Both approaches can compute on the watch using its own sensor.
A WASM binary still needs a way to launch and access the sensor; WAMR presence
alone is not a working app installation method.

Read-only host check: `adb devices -l` completed and listed no devices on this
Mac. This does not establish whether the disconnected watch supports debugging.

### B. Quick App / RPK with a native sensor bridge — candidate, not proven

The firmware contains `service.health`, `subscribeSample`, `getRecentSamples`,
`HEART_RATE`, `system.event`, and `loadLibrary` names. The nearby `WECHAT_APP`
markers mean `loadLibrary` cannot be assumed to be a general-purpose native
loader just from its name.

The current upstream [openvela health implementation](https://github.com/open-vela/frameworks_runtimes_feature/blob/e20440fe7d970609bd3f02e9335b1a85e4fcb148/modules/health_impl.cpp)
subscribes to `algo_heartrate` and returns BPM and a report timestamp. It does
not expose raw PPG or per-beat intervals in that implementation. The firmware's
matching API names are consistent with this design, but do not prove byte-for-byte
equivalence. Those report timestamps must not be treated as individual heartbeats.

Likewise, upstream `system.event` uses registered event/topic mappings and user
events; passing an arbitrary device-topic name does not by itself grant raw
uORB access. A plain JS app is therefore not yet a demonstrated HRV solution.
The useful next RPK test is capability discovery / a minimal permitted native
bridge, before presenting any calculated HRV values.

Xiaomi documents [RPK deployment through its developer Mi Fitness build](https://iot.mi.com/vela/quickapp/en/guide/other/faq.html).
That is not a guarantee the retail phone app or this model exposes that menu.
The [community o65m ROM project](https://github.com/s12mcOvO/REDMI-Watch5-esim-Unofficial-ROM)
advertises additional RPK slots, not unrestricted sensor/native access.

### C. Main-firmware extension — research fallback

Embedding a native sensor bridge or a startup loader into the AP firmware is a
possible engineering direction. It requires validating executable-image
acceptance, boot/verification constraints, a suitable hook and a working
recovery procedure. None of that is established by rebuilding resource ROMFS.

Every uncompressed member of the supplied stock and `Mod_App` ZIPs was compared
using SHA-256: **only `vela_quickapp.bin` differs**. The AP image is unchanged.
The local modification tool removes selected bundled RPKs and updates their
index. This demonstrates resource/app packaging changes in these files; it does
not demonstrate that a modified AP executable will boot or that Lua was added.

## Recommended next step

User clarification: nothing has been installed or modified. The intended Android
tool is called “notifier” by the user, assumed to mean Notify for Xiaomi; the
exact app edition and version have not been confirmed.

The original [firmware modification project's author](https://www.bandbbs.cn/threads/24021/)
describes using Notify for Xiaomi or AstroBox to upload the modified OTA, but
explicitly identifies **3.110.029** as the tested release. This is not verification
of the supplied **3.110.078_Mod_App.zip** on the user's hardware.

First establish whether a small known-compatible RPK installs on stock
3.110.078 using the phone tool's app-installation function. A successful install
would remove the need for Mod_App merely to create an app slot. If the watch
rejects installation for app-count/storage reasons, Mod_App may address that
specific obstacle; it still supplies no verified native loader or raw PPG API.

Do not present Mod_App installation as an HRV installation step yet. Neither the
`.canopus` module nor its ELF is a firmware-update archive. Investigate debugging
access or an allowed Quick App native bridge separately. Once native execution
and live PPG access are proven, reuse the existing on-watch HRV engine.

## Downgrading to restore Lua

No older eSIM firmware containing a usable Lua runtime has been identified or
examined in this project. The absence of recognizable Lua signatures in
3.110.078 does not establish that Lua was removed by an update.

Two primary community sources distinguish the possibilities:

- [m0tral's eSIM development post](https://t.me/mi_watch_news/221) explicitly
  lists adding a Lua engine as future work. This supports treating Lua as a
  proposed addition for that build, not an established feature recoverable by
  downgrade. It does not prove the state of every older release or completion
  of the proposed work.
- [An eSIM owner's research notes](https://github.com/sensen1234/RedmiWatch5-ReserchNote)
  describe downgrading 1.2.174 to 1.1.157 using Notify for Xiaomi to address
  Quick App installation restrictions, and discuss 1.1.163. They do not report
  Lua working after downgrade; their separate Lua section says Lua watchfaces
  are unavailable.

These reports do not verify downgrading 3.110.078 to a 1.x release. The supplied
OTA script references efuse versions, but its checks alone do not establish
the device's current fuse values or enforced downgrade policy.

Before considering a downgrade, inspect the exact older o65m firmware offline
for both a Lua runtime and a usable native-loading path. Lua alone would still
not validate Canopus startup or raw sensor access. The current HRV module's
native bindings target 3.110.078 only and must be re-derived and verified for
any different firmware; do not reuse that module on an older build.

## Reproduction and evidence

- Run `python3 scripts/audit_o65m_runtime.py` from the project root.
- `runtime-audit.json`: exact AP hash, runtime scans, table entries and ZIP hashes.
- `disassembly/`: relevant Thumb instruction excerpts; literal pools at the end
  of a slice are data even if the disassembler displays them as instructions.
- `firmware-runtime-scan.json`, `ap-runtime-strings.txt`: broader discovery output;
  broad strings include false positives and are not proof on their own.
- `romfs-inventory.json`: file names/sizes in the examined resource partitions.
- Upstream source snapshot: `frameworks_runtimes_feature`
  `e20440fe7d970609bd3f02e9335b1a85e4fcb148`; it is a comparison reference, not a
  claim to be the source used to build Xiaomi's proprietary firmware.

No firmware image was edited or flashed and no watch settings were changed.
