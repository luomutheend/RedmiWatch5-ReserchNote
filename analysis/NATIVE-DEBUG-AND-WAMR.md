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
