# Native Debugging, Bluetooth Networking & Dynamic Module Loading (`o65m`, FW `3.110.078`)

All findings below are statically verified against stock `vela_ap.bin` (SHA-256 `5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400`, load base `0x605C0000`).

## 1. Built-In Capabilities Inventory

`g_builtins` starts at VA `0x611801D0` (24-byte entries, **117 built-in commands**). Key debug, network, and runtime entries:

| Built-in | Entry VA | Stack | Notes |
| --- | --- | --- | --- |
| `iwasm` | `0x607D0201` | 64 KB | WAMR runtime (`--interp`, AOT v3 `thumbv8m.main`, `--native-lib=*.so`) |
| `nsh` / `sh` | `0x6084F985` / `0x6084F9CD` | 4 KB | NuttX shell (supports `insmod`, `rmmod`, `lsmod`, `exec`) |
| `ftpd_start` | `0x6062D949` | 4 KB | Full NuttX FTP daemon |
| `bttool` | `0x610FF099` | 8 KB | Bluetooth CLI tool |
| `miwear_bluetooth` | `0x608ED1F5` | 50 KB | Companion BT stack with RFCOMM SPP + `euv_pty` bridge |
| `uorb_listener` | `0x608D24E1` | 4 KB | Live uORB sensor topic inspector |
| `qjs` | Built-in | — | Standalone QuickJS CLI |
| `adbd` | `0x60824EF5` | 8 KB | **USB-only** (`microADB/hal/hal_uv_client_usb.c` → `/dev/adb0`); **no TCP HAL** |

## 2. Bluetooth Network & Offline Serial Debugging Paths

1. **No TCP ADB**: `adbd` only links `hal_uv_client_usb.c` (`adb_uv_usb_setup`), not `hal_uv_client_tcp.c`. Without a physical USB debug port, `adbd` cannot be accessed over Wi-Fi or Bluetooth.
2. **Bluetooth IP Networking (`bt-net` / `tun0`) + Reverse-TCP**:
   - The firmware checks `wlan0`, `bt-pan`, `bt-net`, and `tun0` (`0x61211620..0x61211630`), and exposes `wt_bt_network_event_cb` (`0x612C46A4`).
   - Classic Bluetooth `bnep`/`panu` drivers are **not** compiled in; IP over Bluetooth is provided via companion tunneling (`bt-net` / `tun0`).
   - Because Bluetooth tethering is behind phone NAT, an **outbound reverse-TCP agent** (`debug_bridge/debug_agent.c` + `debug_bridge/debug_server.py`) works seamlessly across both `bt-net`/`tun0` and `wlan0`.
3. **Pure Offline Bluetooth SPP Serial (`euv_pty`)**:
   - `miwear_bluetooth` compiles `miwear_rfcomm_server_init` (`0x6121CA6C`), `bt_sal_spp_server_start`, and `rfcomm_pty_read_start` (`0x6121C954`), bridging Classic Bluetooth RFCOMM SPP directly to a NuttX PTY (`euv_pty`). This provides a future path for zero-IP Bluetooth serial NSH console (`/dev/rfcomm0` on Linux, `/dev/cu.*` on macOS).

## 3. WAMR (`iwasm`) — 691 Exported Native Symbols

`vela_ap.bin` embeds a **691-entry WAMR `NativeSymbol` table** at `0x61A5E000..0x61A66000` (16-byte structs `{name, fn_ptr, signature, attachment}`). Verified key signatures:

| Symbol | WAMR Signature | Function VA |
| --- | --- | --- |
| `socket` / `connect` / `bind` / `listen` | `(iii)i` / `(i*i)i` / `(i*i)i` / `(ii)i` | `0x607CF941` / `0x607CEA19` / `0x607CE915` / `0x607CEE25` |
| `send` / `recv` / `accept4` / `poll` | `(i*ii)i` / `(i*ii)i` / `(i**i)i` / `(*ii)i` | `0x607CF719` / `0x607CF4B5` / `0x607CE8F1` / `0x607CF1C9` |
| `open` / `read` / `write` / `close` / `ioctl` | `($i*)i` / `(i*i)i` / `(i*i)i` / `(i)i` / `(ii*)i` | `0x607CF17D` / `0x607CF475` / `0x607CFCA1` / `0x607CEA05` / `0x607CED79` |
| `posix_spawn` / `task_spawn` / `waitpid` | `(*$**$$)i` / `($i**$$)i` / `(i*i)i` | `0x607CF1E9` / `0x607CFA85` / `0x607CFC81` |
| `insmod` / `rmmod` | `($$)i` / `(*)i` | `0x607CED51` / `0x607CF535` |
| `dlopen` / `dlsym` / `dlsymtab` / `dlclose` | `($i)i` / `(*$)i` / `(*i)i` / `(*)i` | `0x607CBB61` / `0x607CBB89` / `0x607CBBB1` / `0x607CBB35` |
| `property_set_buffer` | `($*i)i` | `0x607D1871` |

## 4. Dynamic Module Loading (`iwasm` vs `insmod`/`dlopen`)

- **Why stock `insmod` fails on external symbols**: Static scanning confirms `vela_ap.bin` does **not** link a populated kernel `board_symtab` (symbols like `open` or `orb_subscribe` have no kernel symtab entry).
- **Recommended Solution 1 (WASM / AOT)**: Use `iwasm --interp` for zero-compile rapid iteration, and `wamrc --target=thumbv8m.main` (AOT v3, matching `/etc/ofonod.aot`) for native Cortex-M speed—getting all 691 POSIX/socket/device/spawn APIs for free.
- **Recommended Solution 2 (Native ARM ELF / Canopus)**: Call `dlsymtab(custom_table, count)` from a tiny `iwasm` loader to register the exact firmware VAs your native module needs, then call `dlopen()` / `insmod()`—or package as a WAMR native library (`--native-lib=mod.so` exporting `init_native_lib` / `get_native_lib`).

## 5. One-Time `rcS` Persistent Boot Hook (`--enable-boot-hook`)

`patch_o65m_3110078.py --enable-boot-hook` patches the 159-byte tail of `/etc/init.d/rcS` at AP offset `0x112EF78` (VA `0x616EEF78`), preserving `healthd`, `chargerd`, `charger_manage`, `power_log`, `rm -r /data/running`, and `miwear_algo_service`, disabling `onetrack &`, and appending:

```sh
sh /data/quickapp/files/com.hrv.o65m/boot.sh &
```

Because QuickApps can write files to `internal://files/...` (mapped to `/data/quickapp/files/<package>/...`, verified via `0x612D30B8`), you can update `boot.sh`, `debug_agent.wasm`, `.aot`, or `.so` modules over Wi-Fi via your QuickApp without ever reflashing full firmware again.

## 6. Real-Hardware Verification (`v0.9.1`) & Verified ABI Pitfalls

Tested live on a physical REDMI Watch 5 eSIM (`miwear.watch.o65m`) running `3.110.078_o65m_hrv_debloat_debug_mod.zip` (`v0.9.1`) with the `debug_bridge/debug_agent.wasm` reverse-TCP agent over `bt-net`.

### Live Hardware Telemetry (`2026-12-14`)

- **`uname -a`**: `NuttX REDMI Watch 5 eSIM 64B1 0.0.0 280016c9 Aug 10 2026 22:45:51 arm ap`
- **`free`**:
  - `Umem`: `34,725,360 B` total (~33.1 MiB; `22,389,260 B` used / `12,336,100 B` free)
  - `GImageCache`: `13,631,488 B` total (`8,543,856 B` free)
  - `uncache`: `524,288 B` total (`509,388 B` free)
- **`df`**:
  - `/data`: `63,056 x 32 KB` blocks (`57,592` blocks / ~1.80 GB free)
  - `/quickapp`: `4,876 x 512 B` blocks (`2,496,512 B` / ~2.38 MB total — confirming `/quickapp` ROMFS debloat)
  - **`/tmp`: `31 x 512 B` (`15,872 B` / 15.5 KB total tmpfs!)** — temporary files written to `/tmp` (such as command input/output buffers) must remain tiny and always be unlinked immediately after use.
- **`ifconfig`**:
  - `bt-net`: `Link encap:TUN at RUNNING mtu 1518`, `inet addr:10.1.10.2`, `DRaddr:10.1.10.1`, `Mask:255.255.255.0`, zero errors — outbound reverse-TCP rides cleanly over the phone-tethered `bt-net` NAT tunnel.
  - `cell-net` / `cell-mms`: `DOWN`; `lo`: `127.0.0.1`
- **`ps`**: Active system processes verified concurrently alongside `com.hrv.o65m` and `debug_agent.wasm`: `nsh_main`, `rptun` (`APTEE`, `CPSYS`, `SENSYS`, `AUDSYS`, `CPAT`), `iwasm --disable-bounds-checks --max-threads=1 /etc/ofonod.aot`, `miwear`, `healthd`, `miwear_algo_service`, `iwasm --interp --heap-size=16384 /data/quickapp/files/com.hrv.o65m/debug_agent.wasm`, `com.hrv.o65m`, `/bin/sh`.

### Five Critical NuttX / WAMR / Vela ABI Pitfalls Discovered & Fixed

1. **NuttX `fcntl.h` Flags & WAMR `open_wrapper @ 0x607CF17C`**:
   - NuttX defines `O_RDONLY=0x0001`, `O_WRONLY=0x0002`, `O_CREAT=0x0004`, `O_EXCL=0x0008`, `O_APPEND=0x0010`, **`O_TRUNC=0x0020`** (NOT Linux `0x0200`/`0x0040`; passing `0x0010` activates `O_APPEND`, which replays previous command output instead of truncating).
   - Disassembly of `open_wrapper` (`0x607CF17C`) shows it dereferences a non-NULL 3rd argument (`ldr r2, [r4]`). Callers must pass `&mode` (a pointer to `int mode = 0644`), never `(void *)0644`.
2. **WAMR `posix_spawn_wrapper @ 0x607CF1E8` & `/bin/sh` vs `/bin/nsh`**:
   - `posix_spawn_wrapper` passes `argv[]` / `envp[]` element pointers directly to NuttX without WASM-to-native pointer translation. Callers must pass `argv=NULL, envp=NULL` to `/bin/sh` and supply commands via redirected `fd 0/1/2` (`/tmp/dbg_in.sh` ending in `\r\nexit\r\n` and `/tmp/dbg_out.txt`, unlinking both beforehand).
   - Always spawn `/bin/sh` (`0x6084F9CD`, invokes `nsh_consolemain` with `is_sh=1`), NOT `/bin/nsh` (`0x6084F985`, which runs `nsh_initialize()` and blocks on console I/O).
3. **WAMR `-nostdlib` Entry Signature**:
   - Export `int main(void)` and read `<ip>:<port>` from `/data/quickapp/files/com.hrv.o65m/debug_target.txt` rather than relying on WAMR `argc`/`argv` guest heap allocation; invoke with `iwasm --interp --heap-size=16384`.
4. **Xiaomi Vela `@system.file.writeArrayBuffer`**:
   - Vela's JS shim accesses `.buffer` on the passed object, so it expects a `Uint8Array` (passing a raw `ArrayBuffer` throws `ArrayBuffer Object Expected`).
   - `file.writeArrayBuffer` does **not** truncate an existing longer file, leaving trailing stale bytes that break WAMR magic/section validation (`WASM module load failed: unexpected end`). Always call `file.delete` before `file.writeArrayBuffer`.
5. **NuttX NSH Shell Syntax**:
   - NSH does not support `2>&1` (redirect stdout only with `>> .../boot.log &`), and built-in `ls` rejects `-a` (`nsh: ls: argument invalid`; use `ls -l`).

### One-Tap Wi-Fi Staging Workflow

1. Run `python3 debug_bridge/debug_server.py --host 0.0.0.0 --port 9999 --stage-port 9998` on your computer (HTTP staging on `:9998`, reverse-TCP console on `:9999`; sends 5 s `ping` keepalive by default to keep `bt-net` NAT warm).
2. In the HRV QuickApp (`v0.6.6+`, **导出** page), enter your computer's LAN IP and tap **「安装调试桥」** to fetch `/debug/bundle` and stage `boot.sh`, `debug_target.txt`, and `debug_agent.wasm` into `/data/quickapp/files/com.hrv.o65m/`.
3. Reboot the watch; `rcS` invokes `boot.sh` (`boot.sh` consumes itself first via `mv` to prevent bootloops), waits 15 seconds for `bt-net`, and launches `debug_agent.wasm`, connecting an interactive `ap>` root NuttX shell to `debug_server.py`.

## 7. Live Display/DVFS Bottleneck Diagnosis & Offline `333.3 MHz` UI Boost

Using live read-only `/proc` telemetry over `debug_agent.wasm`, we isolated the root cause of non-watchface list scroll stutter on `o65m`:

- **Eliminated suspects**:
  - **MIPI D-PHY ULPS**: `/proc/mipi` `pm enter ulps count` remained **`0`** across idle and continuous list scrolling (`dphy power state = on`, 1 data lane @ 500 Mbps).
  - **Fixed 30 Hz VRR / TE blocking**: `/proc/fb` `framerate set count = 0`, `te busy count = 0`, and active scrolling achieved `+460` `pandisplay` frames out of `+545` TE IRQs (**84.4%**).
- **Actual culprit**:
  - Static disassembly of `vela_ap.bin` confirms `marconi_modem_rptun_start` is the *only* firmware caller of `cpufreq_qos_update_request` (`0x60F3F40C`). Neither touch (`tp_gtw623_read`), LVGL, nor `miwear-refresh` votes for a higher CPU/GPU OPP during UI interaction.
  - Across active list scrolling at stock settings, `/proc/dvfs/clk_ap_main` stayed pinned at **`200 MHz` (`650 mV`)** while `/proc/gpu` showed ~5.5–7.2 GPU completion interrupts (`gpu_int_count`) and frequent clock-gating transitions per frame, causing occasional missed 16.67 ms TE windows.

### Live 4-Tier DVFS Hands-On A/B Comparison

| Tier | `clk_ap_main` | `clk_com_main` | `clk_gpu` | `VCORE` | `Δpandisplay / Δte_irq` | Subjective Smoothness |
| --- | --- | --- | --- | --- | --- | --- |
| Stock | `200 MHz` | `125 MHz` | `200 MHz` | `650 mV` | `460 / 545` (**84.4%**) | Noticeable frame-drop micro-stutter |
| Tier A | `250 MHz` | `125 MHz` | `200 MHz` | `700 mV` | `1,007 / 1,162` (**86.7%**) | Visible improvement |
| **Sweet Spot** | **`333.3 MHz`** | **`200 MHz`** | `200 MHz` | **`750 mV`** | `1,154 / 1,348` (**85.6%**) | **Smooth & responsive (~41% lower $V^2 f$ dynamic power vs 500 MHz)** |
| Tier B | `500 MHz` | `200 MHz` | `200 MHz` | `800 mV` | `808 / 982` (**82.3%**) | Negligible stutter |

### Offline Firmware Integration (`/quickapp/ui_boost.wasm` + `/quickapp/u.sh`)

Note that `cpufreq_qos` (`0x61A815B8`) only exposes `[26, 50, 200, 250, 500]` MHz whereas the hardware PLL table (`0x6191E524`) provides the intermediate `750 mV` step (which `dvfs_clk_set_rate` sets to `333,333,333 Hz` when `394,000,000 Hz` is written, provided `dvfs_cpufreq_target_index` at `0x60F63664` has already raised `clk_com_main` to `200 MHz` and set `dvfs_phy_bus_div(1)`).

1. **Staging sequence**:
   - Boost: `xr_dvfs_qos add uib 500000 500000` (enables `clk_com_main=200 MHz` + `bus_div(1)`), followed immediately by `echo 394000000 > /proc/dvfs/clk_ap_main` (`333.3 MHz @ 750 mV`).
   - Restore: `xr_dvfs_qos rmv uib` (restores `200 MHz @ 650 mV`, `clk_com_main=125 MHz`, `bus_div(0)`).
2. **Zero-idle-drain state machine (`debug_bridge/ui_boost.c` → `debug_bridge/ui_boost.wasm`, 2,494 B)**:
   - Polls `/proc/fb` via read-only WAMR `open`/`read` (0 wakelocks held):
     - **Screen OFF** (`sleep in count != sleep out count`): unboosts immediately and sleeps 500 ms.
     - **Screen ON**: polls every 50 ms; engages `333.3 MHz` when `pandisplay` jumps `>= 2` frames in 50 ms or sustains `>= 1` frame across two consecutive 50 ms windows (`>= 10 FPS`, ignoring 1 Hz AOD/watchfaces), and restores `200 MHz` after 1.8 s of static screen.
   - **Kill-switch**: creating `/data/no_uiboost` causes `ui_boost.wasm` to unboost and exit cleanly.
3. **Offline Packaging**:
   - `patch_o65m_3110078.py` (`--enable-ui-boost`, included in `--all`) invokes `sh /quickapp/u.sh &` in the `rcS` tail (alongside `/data/quickapp/files/com.hrv.o65m/boot.sh &` when `--enable-boot-hook` is also set).
   - `patch_quickapp_romfs.py --inject-ui-boost debug_bridge/ui_boost.wasm` embeds `/quickapp/u.sh` and `/quickapp/ui_boost.wasm` directly into `vela_quickapp.bin` for zero-setup offline smoothness out of the box.
