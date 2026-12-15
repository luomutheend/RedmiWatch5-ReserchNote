# Canopus Pre-Bake Binaries (`o65m`, FW `3.110.078`)

This directory stores the hardware-verified Canopus runtime binaries pre-baked into `/quickapp/` ROMFS for `3.110.078_o65m_hrv_debloat_canopus_mod.zip`.

## Provenance & Checksums

- Source repository: [`xxvinciaxx/Canopus` (`feat/o65m`)](https://github.com/xxvinciaxx/Canopus/tree/feat/o65m), commit `af13069d`
- Target: `redmi-watch-5-esim-3.110.078`

| File | Size (bytes) | SHA-256 | Role |
|---|---:|---|---|
| `canopus_supervisor.elf` | `128748` | `5fd3e0512de14ee5193aec3dee797ae67968c05ff49ec9815b3dad88f873fb6b` | `ET_REL` NuttX kernel module (`insmod` entry `module_initialize`), provides `L2 0x43`, `/dev/canopus`, and native Manager UI |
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
| `cpu_freq-1.0.1.canopus` | `17920` | `95f0ce00936de54e36aaaa52a7af67b8d6c7d1c9970905f4425fe924f15d9b2c` | Optional installable Canopus module (source in `canopus/modules/cpu-freq-o65m/`) providing on-watch 200 / 333.3 / 500 MHz (`dynamic` / `always`) CPU frequency selection via the pre-baked `debug_bridge/ui_boost.wasm` v2.0 daemon (`/data/cpu_freq_mode`, `/tmp/cpu_freq_reload`, `/tmp/uib_state`) |
| `video_player-1.0.7.canopus` | `33280` | `57e56dce1a2af276b415287b59d063e558f55dc37621c66ba350c9ed7c379976` | Optional installable Canopus hardware H.264/AAC video player module (source in `canopus/modules/video-player-o65m/`, research in `../analysis/VIDEO-PLAYER-O65M.md`): drives Hantro x170 VPU + VG-Lite GPU + `/dev/audio/pcm0p` with runtime 3–5 MB Non-Cacheable MPU heap slicing, two-stage `devsink@display flush eos` exit fix, and non-blocking `bt-net` HTTP/1.0 pull (`serve_video.py`) |
