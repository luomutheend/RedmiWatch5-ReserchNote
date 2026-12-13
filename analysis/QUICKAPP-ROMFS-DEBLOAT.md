# QuickApp ROMFS (`/quickapp`) Debloat, Pre-Baking & `onetrack` Telemetry Removal

Target: **REDMI Watch 5 eSIM (`miwear.watch.o65m`, FW `3.110.078`)**.

## 1. `vela_quickapp.bin` Structure

`vela_quickapp.bin` in `3.110.078.zip` is an unsigned `-rom1fs-` image (9,304,064 bytes / `0x8DF800`, volume name `quickapp`) built with 512-byte file-data alignment (`genromfs -a 512`) and padded to a 1024-byte boundary. `ota.sh` flashes it directly via:

```sh
dd if=/ota/vela_quickapp.bin of=/dev/quickapp bs=32768
```

### Stock Inventory Highlights

- **40 files total**: 24 `.rpk` archives, `rpk_info.json`, and 15 files under `framework-patches/`.
- **3 orphaned duplicate `.rpk` files** (~2.03 MB wasted space) are present in the stock ROMFS but not even referenced in `rpk_info.json`:
  - `com.ximalaya.wearsmart.release.5.1.0.rpk` (1,207,849 B)
  - `com.bcz.watch.release.1.0.5.rpk` (685,707 B)
  - `com.netease.vela.release.1.0.35.rpk` (133,735 B)
- **`rpk_info.json` schema**:
  ```json
  {
    "appList": [
      {
        "fileName": "com.vela.calculator.release.1.0.9.rpk",
        "package": "com.vela.calculator",
        "versionName": "1.0.9",
        "versionCode": 10
      }
    ]
  }
  ```
- **`framework-patches/config.json`**: Maps `com.tencent.wechatrtos` to `wchat_65/` override bytecode (`index.jsc`) and emoji PNG assets. When `com.tencent.wechatrtos` is removed, `patch_quickapp_romfs.py` automatically strips the unused `framework-patches/wchat_65/` tree.

## 2. Usage (`scripts/patch_quickapp_romfs.py`)

```bash
# Inspect stock /quickapp inventory
python3 scripts/patch_quickapp_romfs.py 3.110.078.zip --list

# Standard debloat (saves ~6.49 MB) + pre-bake HRV QuickApp into /quickapp
python3 scripts/patch_quickapp_romfs.py 3.110.078_o65m_hrv_mod.zip \
  --debloat \
  --inject com.hrv.o65m.release.0.6.4.rpk \
  -o 3.110.078_o65m_hrv_debloat_mod.zip

# Aggressive debloat (keeps only Calculator + injected apps, saves ~8.82 MB)
python3 scripts/patch_quickapp_romfs.py 3.110.078_o65m_hrv_mod.zip \
  --debloat-aggressive \
  --inject com.hrv.o65m.release.0.6.4.rpk \
  -o 3.110.078_o65m_hrv_minimal_mod.zip
```

All generated images are re-parsed and checked for:
- `-rom1fs-` superblock checksum (`sum == 0` over first 512 bytes)
- Every directory and file entry header checksum (`sum == 0`)
- 512-byte sector alignment for every regular file payload
- 1-to-1 match between `rpk_info.json` entries and embedded `.rpk` manifests
- Total image size `<= 9,304,064` bytes (stock `/dev/quickapp` ceiling)

## 3. `vela_ap.bin`: Disabling `onetrack` Telemetry (`--disable-onetrack`)

Inside `vela_ap.bin`, the embedded `NSHInitVol` ROMFS starts at file offset `0x00D278F8` (VA `0x612E78F8`, size 4,233,248 B). Its `/etc/init.d/rcS` script launches the Xiaomi telemetry daemon `onetrack &` at AP file offset **`0x0112EFAA`** (VA `0x616EEFAA`), more than 4 MB past the 512-byte superblock checksum region.

Because ROMFS file payloads are not checksummed, replacing the 10 bytes `onetrack &` with `#onetrack ` (a 10-byte shell comment) disables telemetry startup in place with zero length change and zero ROMFS checksum impact.
