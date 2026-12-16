# Canopus Pre-Bake Binaries (`o65m`, FW `3.110.078`)

This directory stores the hardware-verified Canopus runtime binaries pre-baked into `/quickapp/` ROMFS for `3.110.078_o65m_hrv_debloat_canopus_mod.zip`.

## Provenance & Checksums

- Source repository: [`xxvinciaxx/Canopus` (`feat/o65m`)](https://github.com/xxvinciaxx/Canopus/tree/feat/o65m) (with o65m Manager `detail_module_id` & `LV_EVENT_VALUE_CHANGED=29u` fixes)
- Target: `redmi-watch-5-esim-3.110.078`

| File | Size (bytes) | SHA-256 | Role |
|---|---:|---|---|
| `canopus_supervisor.elf` | `129232` | `9691bcb63ee057ca83f66136d6538f7ea0cbf29e54066b226fbf982a836a4b6b` | `ET_REL` NuttX kernel module (`insmod` entry `module_initialize`), provides `L2 0x43`, `/dev/canopus`, and native Manager UI |
| `manager_icon.bin` | `54768` | `d0573a7caae7e6534934f7567c2060be92dae2bc0fa7cd8e7026b1e46848452c` | LVGL v9 ARGB8888 launcher/notification icon (`lv_image_header_t` magic `0x19`), staged to `/data/canopus/manager_icon.bin` |

## Zero-Manual-Install Boot Flow (`/quickapp/u.sh`)

When built via `scripts/patch_quickapp_romfs.py --inject-canopus-supervisor ... --inject-canopus-icon ... --inject-canopus-init ...`, `/quickapp/u.sh` automatically runs after boot (`--enable-ui-boost` / `--all` `rcS` hook) and performs:

1. Marks `/tmp/.canopus_started` so user `boot.sh` does not double-load Canopus.
2. Starts `/quickapp/ui_boost.wasm` (if embedded).
3. Creates `/data/canopus/` and copies `/quickapp/manager_icon.bin` -> `/data/canopus/manager_icon.bin` if missing.
4. Checks kill-switch `/data/no_canopus` and anti-bootloop guard `/data/canopus/.loading` (keeps `if` nesting `<= 2` levels for NuttX NSH `CONFIG_NSH_NESTDEPTH=3`).
5. Loads `/data/canopus/supervisor.elf` (user override priority) or `/quickapp/canopus_supervisor.elf` (ROMFS fallback) via `insmod`.
6. Executes `/data/canopus/cpc_boot_init.wasm` (user override) or `/quickapp/cpc_boot_init.wasm` (ROMFS fallback) via `iwasm --interp --heap-size=16384`.
7. Logs output to `/data/canopus/boot.log` and removes `/data/canopus/.loading` on completion.

## Optional Canopus Modules

| File | Size (bytes) | SHA-256 | Role |
|---|---:|---|---|
| `cpu_freq-1.2.0.canopus` (CI Release) | — | See Release `SHA256SUMS.txt` | Optional installable Canopus module (source in `canopus/modules/cpu-freq-o65m/`) providing eSIM-safe on-watch 200 / 250 / 333.3 / 500 MHz (`dynamic` / `always`) CPU frequency selection via `debug_bridge/ui_boost.wasm` v2.2 (`cpu_freq-1.0.1.canopus` in repo is legacy; prefer GitHub Releases) |
| `scrollbar-1.0.2.canopus` (CI Release) | — | See Release `SHA256SUMS.txt` | Optional lightweight runtime native scrollbar module (source in `canopus/modules/scrollbar-o65m/`): enables `xwin`/`xlist`/`pageview` scrollbars (`AUTO`/`ON`) without firmware patching |
| `video_player-1.0.7.canopus` | `33280` | `57e56dce1a2af276b415287b59d063e558f55dc37621c66ba350c9ed7c379976` | Optional installable Canopus hardware H.264/AAC video player module (source in `canopus/modules/video-player-o65m/`, research in `../analysis/VIDEO-PLAYER-O65M.md`): drives Hantro x170 VPU + VG-Lite GPU + `/dev/audio/pcm0p` with runtime 3–5 MB Non-Cacheable MPU heap slicing, two-stage `devsink@display flush eos` exit fix, and non-blocking `bt-net` HTTP/1.0 pull (`serve_video.py`) |
