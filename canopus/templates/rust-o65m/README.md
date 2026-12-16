# Canopus Rust Module Template (`o65m`, FW `3.110.078`)

Standalone `#![no_std]` Rust Canopus UI module starter pre-configured for **REDMI Watch 5 eSIM (`redmi-watch-5-esim-3.110.078`)**.

## Prerequisites

```bash
rustup target add thumbv8m.main-none-eabi
export CANOPUS_ROOT="$HOME/redmiwatch5esim/Canopus"
CANOPUS_BIN="$CANOPUS_ROOT/target/release/canopus"
```

## Build & Package

1. Copy this directory to `canopus/modules/<your-mod>-o65m/`.
2. Update `module.id` in `Canopus.toml` (`^[a-z][a-z0-9_]{0,15}$`), `package.name` in `Cargo.toml`, and `module_id`/`build_id`/`ENTRY.label` in `src/lib.rs`.
3. Verify the `canopus-abi` / `canopus-runtime` paths in `Cargo.toml` point to your local `$CANOPUS_ROOT/sdk/rust/...`.
4. Build and package:

```bash
"$CANOPUS_BIN" build --manifest Canopus.toml
"$CANOPUS_BIN" package --manifest Canopus.toml --output rust_demo-0.1.0.canopus
"$CANOPUS_BIN" package verify rust_demo-0.1.0.canopus
```

> **Note (`CAN-P1-011`)**: `Canopus.toml` pre-allows `0x61772d69` (`"i-wa"` inside `"redmi-watch-5-esim-3.110.078"` in `ModuleDescriptorV1.target_id`). If your custom `module_id` or `build_id` also contains a 4-byte aligned ASCII slice inside `[0x605C0000, 0x61AB6000)`, add it to `allowed_constants`.
