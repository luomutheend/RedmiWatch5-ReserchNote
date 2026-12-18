# HRV Engine v2.0.0 (`hrv_engine`) — Native Canopus Module for REDMI Watch 5 eSIM (`o65m`)

Native C Canopus module (`canopus_abi = 2`, `target = redmi-watch-5-esim-3.110.078`, `version = 2.0.0`, `version_code = 3`) implementing a zero-import, pure fixed-point multi-sensor HRV & Readiness engine on top of `o65m` NuttX uORB device nodes.

## What's New in v2.0.0

- **Skin Temperature Fusion & Thermal Baseline (`sensor_temp1` + `sensor_accel0.temp_f32` fallback)**: Computes 60s capture average wrist skin temperature (`temp`), tracks a persistent personal EWMA baseline (`btp`), reports signed deviation `ΔT` (`td`), and flags cold peripheral vasoconstriction (`< 30.00 °C`, `cold=1`) which lowers confidence and pauses baseline drift.
- **RSA Respiratory Rate (`resp`, 0.1 brpm)**: Extracts respiratory sinus arrhythmia breathing rate directly from 3-point smoothed RR intervals (no extra hardware power).
- **6-Axis Motion Gating (`sensor_accel0` + `sensor_gyro0`)**: Adds gyroscope angular-velocity magnitude gating (`> 350 mrad/s`, ~20°/s) alongside accelerometer std gating (`> 0.45 m/s²`) to suppress wrist-rotation PPG artifacts (`gyro`, `gyro_max`).
- **Barometer & Altitude Context (`sensor_baro0`)**: Reads ambient pressure (`baro`, 0.1 hPa), computes integer altitude (`alt`, meters), and tags high-altitude sessions (`< 850.0 hPa`, `hi_alt=1`) so altitude-induced HRV/RHR shifts do not corrupt sea-level personal baselines.
- **On-Watch Readiness (`0–100`) & Confidence (`0–100`)**: Fuses RMSSD vs. personal EWMA baseline (`brm`), RHR vs. baseline (`bhr`), `ΔT` thermal stress, and respiratory elevation into a single readiness score (`rdy`) with signal confidence (`conf`).
- **Persistent Personal EWMA Baselines + Config Bugfix**: Fixes the v1.0.1 `save_config` buffer bug and persists `bn`, `brm`, `bhr`, `btp`, `brp` in `/data/canopus/m.hrv_engine/hrv_config.txt` (resettable from UI `诊断与历史 -> 重置个人基线` or `CanopusConnect` `reset_base`).
- **Boot-Safe & Zero-Import**: `prepare()`/`activate()` only register LVGL v9 UI and `CanopusConnect` without opening uORB nodes or starting timers on boot; compiled freestanding with zero libc/libm/float/64-bit-div imports.

## Build & Package (macOS / Linux with `clang` + `lld` + `canopus` CLI)

```bash
cd modules/hrv-engine-o65m

# 1. Build target ELF (.o / .elf) and run zero-import verifier
canopus build --target redmi-watch-5-esim-3.110.078

# 2. Package installable .canopus bundle (ready for L2 0x43 direct install)
canopus package --build
```
