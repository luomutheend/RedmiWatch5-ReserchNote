# HyperOS 4 (`grasslte`) 小核 MCU (Vela/NuttX) 移植可行性研究

本文档记录对 **Xiaomi Watch 5 eSIM HyperOS 4**（代号 `grasslte`，版本 `OS4.0.196.0.VOFAECNXM`）小核 MCU 固件包的二进制逆向比对与可移植资产实现结果。

由于目标设备 **REDMI Watch 5 eSIM (`o65m`, FW `3.110.078`)** 为纯 XRING T1 (ARM Cortex-M55) 单芯片 Vela/NuttX 架构，而 `grasslte` 为高通 Snapdragon W5 (Android 15 大核) + 协处理器 (ARMv8-M Hard-Float Vela 小核) 双核架构，**本研究完全剥离大核 Android `payload.bin` (1.70 GB)，仅聚焦于与 `o65m` 同源的小核 MCU `mcu_res_ota.zip` (299.5 MB)**。

---

## 1. 小核 MCU 分区结构与同源性对比

`grasslte` OTA 包中的 `mcu_res_ota.zip` 包含 9 个镜像（其中 8 个为标准 NuttX `-rom1fs-` 分区，1 个为 ARM ELF32 镜像 `vela_ota.bin`），与 `o65m` 同源分区尺寸对比如下：

| 分区镜像 | `o65m` (`3.110.078`) | `grasslte` (`OS4.0.196.0`) | 备注 |
| :--- | ---: | ---: | :--- |
| `vela_font.bin` | 32,867,328 B (31.3 MiB) | 46,676,992 B (44.5 MiB) | 均为 `-rom1fs-` (`vol='font'`)，OS4 升级为 MiSans v4.009 并拆分日韩字体 |
| `vela_misc.bin` | 19,022,848 B (18.1 MiB) | 97,310,720 B (92.8 MiB) | 均为 `-rom1fs-` (`vol='misc'`)，OS4 重制全部 16 个共用系统提示音 |
| `vela_quickapp.bin` | 9,304,064 B (8.9 MiB) | 100,083,712 B (95.4 MiB) | 均为 `-rom1fs-`，`o65m` 上 QQ 音乐/网易云/百度地图/微信版本反而更新 |
| `vela_app.bin` | 97,461,248 B (92.9 MiB) | 312,045,568 B (297.6 MiB) | `grasslte` 为松散目录 (`launcher.bin` 为 LVGL v9 `cf=10`)；`o65m` 打包为 `<app>.res` |
| `vela_system.bin` | 72,324,096 B (69.0 MiB) | 154,661,888 B (147.5 MiB) | 充电动画均为 57 帧 LVGL v9 `cf=10 flags=0x8` 压缩 I8（`464x464` vs `480x480`） |
| `vela_vendor.bin` | 19,594,240 B (18.7 MiB) | 20,918,272 B (19.9 MiB) | `o65m` 无 `motor/` 目录，故 `grasslte` 的 `motor/*_RTP.bin` 振感波形不适用 |
| `vela_i18n.bin` / `vela_watchface.bin` | — | 4.7 MiB / 78.8 MiB | 表盘为圆形表盘分辨率（466/480），与 `o65m` 方形屏不直接通用 |
| `vela_ota.bin` | — | 655,360 B (640 KiB) | ARMv8-M Hard-Float ELF32 (`NuttX-12.7.2`, `miwear-o61`, `FLASH_BASE=0x10000000`) |

---

## 2. 已完成的极高 / 高可移植性项目

所有“极高”与“高”可移植性项目已通过统一脚本 [`scripts/port_hyperos4_assets.py`](../scripts/port_hyperos4_assets.py)（复用 [`scripts/patch_quickapp_romfs.py`](../scripts/patch_quickapp_romfs.py) 的 `-rom1fs-` 512B 对齐打包与校验引擎）实现并完成实测验证。

### 2.1 HyperOS 4 科学计算器快应用（极高 — 即装即用）
- **文件**：`com.example.calculator.vela.rpk`（`33,684 B`，`sha256=0390f5ae7346`）
- **Manifest**：`package=com.example.calculator.vela`，`name=科学计算器`，`versionName=1.6.1`，`minPlatformVersion=1000`，`designWidth=466`
- **说明**：`grasslte` `vela_quickapp.bin` 中共 5 个 RPK，其余 4 个（QQ 音乐 `1.0.20`、网易云 `1.0.30`、百度地图 `2.9`、微信 `1.0.0`）均旧于 `o65m` 现网版本（`1.0.34` / `1.0.49` / `3.3` / `1.1.0`），仅科学计算器为 HyperOS 4 独有。可直接通过 Canopus / OrionBox 安装或在重打包 `vela_quickapp.bin` 时注入。

### 2.2 HyperOS 4 重制系统提示音（极高 — 无损原地替换 `vela_misc.bin`）
- **共用差异文件（16 个，SHA-256 全部更新）**：
  `AlexaAlarm.wav`、`AlexaReminder.mp3`、`AlexaTimer.wav`、`Bells-1s.mp3`、`Clank.mp3`、`Expect.mp3`、`FadeIn.mp3`、`Flute.mp3`、`Fresh.mp3`、`Latona-15s.mp3`、`MiRemix.mp3`、`NotificationXylophone.mp3`、`Robot.mp3`、`Sunrise.mp3`、`alarm_volume_adjust.mp3`、`camera_click.mp3`。
- **完整保留 `o65m` 独有音频（7 个）**：
  `AlexaAlarm.mp3`、`AlexaTimer.mp3`、`abdominal.mp3`、`box.mp3`、`buzz.mp3`、`pink_noise.wav`、`yogo.mp3`。
- **实测重打包结果**：`19,015,680 B`（原分区上限 `19,022,848 B`，净减少 `5,805 B`），ROMFS 超级块与全量节点校验和通过，未对齐文件数为 `0`。
- **附带提取**：OS4 新增的 `deco.mp3`（66.7 KB）和 `deco_car.wav`（940.5 KB）默认导出至 `sounds/extra_os4_new/`，如需一并打入 `vela_misc.bin` 可加 `--include-new-sounds`（注意 `6K.wav` 为 5.76 MB 产测音，默认忽略）。

### 2.3 HyperOS 4 `MiSans v4.009` 字体栈升级（高 — 体积反降 8.49 MB）
- **替换内容**：将 `o65m` `vela_font.bin` 中的 `MiSans-Regular/Medium/Demibold.ttf`（原 `v4.003`）及 `MiSansF-Medium/Demibold.ttf` 替换为 HyperOS 4 `v4.009`；完整保留 `o65m` 的 `MiSansF-Regular.ttf`（OS4 中已移除该文件，替换为 Semibold）。
- **新增字体**：默认附带 `MiSans-SportVF.ttf`（`11,736 B`）与 `MiClockCondensed.ttf`（`3,100 B`），供 Canopus 原生应用与自定义表盘调用（可通过 `--no-extra-fonts` 关闭）。
- **实测重打包结果**：`24,379,392 B`（原分区 `32,867,328 B`，**节省 `8,487,936 B` / 8.09 MiB**），ROMFS 校验通过，未对齐文件数为 `0`。
- **注意事项**：HyperOS 4 将日文/韩文字形从 `MiSans` 主体拆分到了独立的 `NotoSansJP-Regular.ttf`（5.73 MB）与 `NotoSansKR-Regular.ttf`（6.19 MB），因此替换后中英文显示更轻快且风格对齐 HyperOS 4，但系统级日韩字符可能回退缺字（如需完整日韩支持可保留原版 `vela_font.bin`）。

### 2.4 HyperOS 4 LVGL v9 图标解码与 `o65m` 原生格式转换（高）
- **格式分析**：`grasslte` `vela_app.bin` 中共递归检出 **38 个 `launcher.bin`**（33 个 `128x128` + 5 个 `144x144`），均采用 LVGL v9 头部（`magic=0x19`、`cf=10` 即 `LV_COLOR_FORMAT_I8`、`flags=0`），数据结构为 `12B Header + 1024B BGRA 调色板 + w*h 索引表`。
- **转换结果**：脚本自动解码全部 38 个图标为无损 RGBA PNG，并高质量缩放转换为 `o65m` Canopus 原生规格（`117x117`，LVGL v9 `cf=16` `LV_COLOR_FORMAT_ARGB8888`，`stride=468`，小端 BGRA 像素序列）的 `.bin` 文件，同时输出总览图 `hyperos4_icons_preview.png`（已目视确认色彩通道无反转）。

---

## 3. 脚本用法

```bash
# 运行全部 4 项（提取计算器 RPK + 补丁 vela_misc.bin + 补丁 vela_font.bin + 解码转换 38 个图标）
python3 scripts/port_hyperos4_assets.py \
  --grasslte /path/to/grasslte/bins \
  --o65m /path/to/3.110.078.zip \
  --out-dir hyperos4_port_out \
  --all

# 单独执行某一项
python3 scripts/port_hyperos4_assets.py --grasslte mcu_res_ota.zip --extract-rpk
python3 scripts/port_hyperos4_assets.py --grasslte mcu_res_ota.zip --o65m 3.110.078.zip --patch-misc --patch-font
python3 scripts/port_hyperos4_assets.py --grasslte mcu_res_ota.zip --extract-icons
```

> **刷机提示**：`vela_misc.bin` 与 `vela_font.bin` 均为只读资源分区，建议结合本仓库现网 OTA 重打包流程验证签名/校验机制后再刷入，并始终保留原厂 `3.110.078` 对应分区镜像备份。

---

## 4. 下一步小核 MCU 深入研究方向

仅聚焦与 `o65m` 同源的小核 Vela/NuttX 子系统，后续值得继续推进的方向包括：
1. **`o65m` `vela_app.bin` 内部 `.res` 容器解包与重打包**：逆向 `o65m` 的 `<app>.res` 资源包格式，实现把已转换的 38 个 HyperOS 4 图标及新 UI 切图直接原地替换进 `o65m` 原生系统应用。
2. **`vela_system.bin/charging/` 充电动画移植**：两机充电动画均为 57 帧 LVGL v9 `cf=10 flags=0x8`（LZ4/RLE 压缩 I8），研究其压缩块格式并将 `grasslte` 的 `480x480` 序列重采样为 `o65m` 的 `464x464`。
3. **HyperOS 4 小核新增子系统探索**：`grasslte` `vela_app.bin` 中出现了 `lua` 图标与 `vela_misc.bin/rive/`（Rive 矢量动画资源）及 `keyevent_interceptor.json`，可进一步检查 `grasslte` 小核在 Vela/LVGL 层的配置与脚本能力，评估哪些设计模式可反哺 Canopus 原生模块。

---

## 5. 深入研究 Step 1：`o65m` `EGMI` `.res` 容器逆向与原地图标替换（已完成）

通过对 `o65m` 主固件 `vela_ap.bin` 中 `[IMG_FS]` 模块（`_app_res_list_info_get` @ `0x58c652`、`_app_img_info_get` @ `0x58c23c`）的 Thumb-2 反汇编，已完整破译 `vela_app.bin` 内部全部 58 个 `<app>.res` 资源容器的二进制格式：

### 5.1 `EGMI` `.res` 二进制结构
- **16 字节文件头（小端）**：
  - `0x00` (`char[4]`): `magic = "EGMI"` (`0x494d4745`)
  - `0x04` (`uint32_t`): `app_name_hash = bkdr1313(stem)`（**并非文件校验和**；固件加载后按此字段插入排序以供二分查找；已核验全部 58 个 `.res` 文件 `0` 失配）
  - `0x08` (`uint32_t`): `img_num`（上限 `0x2710` = 10,000）
  - `0x0C` (`uint32_t`): `reserved = 0`
- **索引表（`img_num * 12` 字节，按 `img_hash` 无符号升序排列）**：
  - `uint32_t img_hash`: `bkdr1313(filename)`（如 `bkdr1313("launcher.bin") = 0xe52647b9`）
  - `uint32_t offset`: 载荷相对 `.res` 文件起始的字节偏移
  - `uint32_t size`: 载荷字节长度
- **哈希算法（源自 `0x58c282` / `0x58c316`：`movw ip, #0x521; mla r1, ip, r1, r3`）**：
  ```python
  h = 0
  for b in name.encode("utf-8"):
      h = (h * 1313 + b) & 0xFFFFFFFF
  ```
- **载荷格式（LVGL v9 `cf=10` I8 + `flags=0x0008` RLE 压缩）**：
  - 12 字节 `lv_image_header_t`（`magic=0x19, cf=10, flags=0x0008` 或 `0x0000`）
  - 当 `flags=0x0008` 时紧跟 12 字节 `lv_image_compressed_t`（`method=1` 即 `LV_IMAGE_COMPRESS_RLE`、`compressed_size`、`decompressed_size`）
  - 解压后为 `1024B BGRA 调色板 + w*h 像素索引 + 1B 尾随 0x00`（`alarm.res` 9/9 与 `launcher.res` 193/193 均严格满足 `decompressed_size == 1024 + stride*h + 1`）。

### 5.2 工具实现与实测结果（[`scripts/egmi_res_tool.py`](../scripts/egmi_res_tool.py)）
- 支持 `inspect`、`unpack`（自动解压 `flags=0x0008` 并导出 PNG）以及 `patch-icons`（一键将 HyperOS 4 图标原地刷入 `o65m` `vela_app.bin`）。
- **实测替换覆盖**：
  - `launcher.res` 桌面网格 `96x96` 图标：**30 个**（已通过 `vela_ap.bin` 字符串反查还原 38/40 哈希原名）
  - 各独立 `<app>.res` 内部 `launcher.bin`（`80x80`~`160x160` 自适应匹配原尺寸）：**21 个**
  - 重打包 `vela_app.bin` 体积：`97,174,528 B`（原分区上限 `97,461,248 B`，**净减 `286,720 B`**），ROMFS 校验和、512B 对齐、EGMI 索引与 RLE 往返解码全部通过。

```bash
# 查看或解包任意 o65m .res 容器
python3 scripts/egmi_res_tool.py inspect alarm.res
python3 scripts/egmi_res_tool.py unpack launcher.res ./launcher_unpacked

# 一键将 51 个 HyperOS 4 系统图标原地替换进 o65m vela_app.bin 并生成对比图
python3 scripts/egmi_res_tool.py patch-icons \
  --o65m /path/to/3.110.078.zip \
  --grasslte /path/to/mcu_res_ota.zip \
  --out patched_vela_app.bin \
  --preview icons_compare.png
```

---

## 6. 深入研究 Step 2：`vela_system.bin/charging/` 57 帧 HyperOS 4 充电动画移植（已完成）

### 6.1 二进制对比
- **`o65m` (`3.110.078`)**：`vela_system.bin/charging/` 包含 `charge0.bin` ~ `charge56.bin` 共 57 帧，全部为 LVGL v9 `cf=10 flags=0x0008`（RLE 压缩 I8），分辨率 **`464x464`**，原始总大小 `5,992,343 B`。
- **`grasslte` (`OS4.0.196.0`)**：`vela_system.bin/charging/` 同样为 `charge0.bin` ~ `charge56.bin` 共 57 帧、完全同构的 LVGL v9 `cf=10 flags=0x0008`，分辨率 **`480x480`**，原始总大小 `11,012,790 B`；视觉升级为 HyperOS 4 冰蓝银光波纹 + 星尘粒子光环。
- **附注（`startup/` 开机动画）**：`o65m` `startup/` 为 LVGL v9 `cf=16` (`112x112`)，而 `grasslte` `startup/` 仍使用旧版头部 (`0x05`)，不与 `o65m` 同构，故本次 `vela_system.bin` 补丁聚焦于 57 帧充电动画。

### 6.2 实现与实测结果（`scripts/port_hyperos4_assets.py --patch-charging`）
- 复用 `scripts/egmi_res_tool.py` 的 LVGL v9 RLE-I8 编解码器，对全部 57 帧执行 `480x480 -> 464x464` Lanczos 重采样、`FASTOCTREE` 256 色 RGBA 量化及 RLE 重编码（保留 `+1B` 尾随 `0x00` 约定），并逐帧执行往返解码校验。
- **实测重打包结果**：
  - `charging/` 57 帧总大小由原厂 `5,992,343 B` 降至 **`2,510,696 B`**（无抖动量化大幅提升 RLE 压缩率，画质平滑无色带）
  - 重打包 `vela_system.bin` 体积：**`68,844,544 B`**（原分区上限 `72,324,096 B`，**净省 `3,479,552 B` / 3.32 MiB**），ROMFS 全量校验和与 512B 对齐全部通过。

```bash
python3 scripts/port_hyperos4_assets.py \
  --grasslte /path/to/mcu_res_ota.zip \
  --o65m /path/to/3.110.078.zip \
  --out-dir hyperos4_port_out \
  --patch-charging
```

---

## 7. 深入研究 Step 3：`grasslte` 小核新增子系统与运行时边界（已完成）

通过对 `grasslte` 小核 `vela_misc.bin`、`vela_app.bin`、`vela_ota.bin` 与 `o65m` 主固件 `vela_ap.bin` 的符号及配置比对，明确了小核架构的软硬件边界与不可直接移植原因：

| 子系统 / 资源 | `grasslte` (`OS4.0.196.0`) 实测内容 | `o65m` (`3.110.078`) 固件状态 | 移植结论与启发 |
| :--- | :--- | :--- | :--- |
| **`vela_ota.bin` / MCU 芯片** | `655 KB` ARM ELF32，含 `bes_chip_init_early`、`bes m33 wdt`、`bes a7`、`/dev/bes_flash` —— 证实小核为 **恒玄 BES 协处理器**（`NuttX-12.7.2`, `miwear-o61`） | `1.33 MB` 裸镜像，XRING T1 (Cortex-M55) + `BESPOWER`/`sy6103x` 充电 IC | **二进制代码不可跨芯片直接运行**；但所有 ROMFS / LVGL v9 / QuickApp / TTF / 音频 / JSON 资源层 100% 同源互通 |
| **`vela_misc.bin/rive/`** | 9 个 **Rive v7 (`RIVE\x07\x00`)** 矢量交互动画（`7.6 KB ~ 32.1 KB`，用于新手引导：表冠旋转、按键暂停/切换等） | `vela_ap.bin` **未编译 Rive 运行时**（0 符号命中） | 不可由 `o65m` 原生界面直接播放；但验证了 Vela OS4 用 ~20 KB 矢量动画替代数 MB 帧序列的演进方向 |
| **`keyevent_interceptor.json`** | 定义圆屏侧键边缘触控指示器贝塞尔曲线（`home_key: 59.1°`、`down_key: 120.6°`，7 个控制点） | `vela_ap.bin` **无 `keyevent_interceptor` 符号**（0 命中） | OS4 圆屏侧键反馈专属配置，`o65m` 方屏固件无对应解析逻辑 |
| **`lua` (`lua.res` / `lua/`)** | `grasslte` `vela_app.bin/lua/` 仅含单个 `launcher.bin` 图标，无 `.lua` 脚本 | `o65m` `lua.res` 同样仅含 `launcher.bin`；`vela_ap.bin` **无 `luaL_`/`lua_pcall`/`liblua` 符号**（0 命中） | 仅为小米内部测试占位图标，量产 `o65m` 固件未编入 Lua 虚拟机 |
| **`spec/spec_config.json`** | `33,887 B` MIoT-Spec-v2 (`miwear-o61:1`)，共 9 个服务；较 `o65m` 新增 **`gesture`** 服务（`Hand Gesture Name` + `Detected Hand Gesture Event`）及 `motion-data` 的 **`Vitality Goal Achieve`** 事件 | `26,048 B` (`miwear-o65m:2`)，共 8 个服务（无 `gesture`） | `o65m` 缺少手势识别算法与后端服务绑定，不可仅靠替换 JSON 开启；但提供了 OS4 MIoT 服务字段参考 |
| **`home/*.json` & `activities/os40anim/`** | `default_widget.json` (`3x2` 网格、最多 8 页)；`activities/os40anim/` 含 240 帧 `480x480` LVGL v9 RLE-I8 活力环达标动画（`red`/`green`/`blue`/`rgb` 各 60 帧） | `o65m` 活力环动画封装于 `activities.res`（`EGMI` 容器） | 如有需要，可借助 `egmi_res_tool.py` 进一步探索 `activities.res` 对应达标动画帧的替换 |

### 总结：面向 `o65m` 的 HyperOS 4 小核移植完整工具链
至此，面向 `o65m` 的全部高价值小核可移植资产均已工具化并实测通过 ROMFS/EGMI/LVGL v9 校验：
1. **快应用**：`scripts/port_hyperos4_assets.py --extract-rpk`（科学计算器 `v1.6.1`）
2. **系统提示音**：`scripts/port_hyperos4_assets.py --patch-misc`（16 个重制音效原地替换，保留 `o65m` 独有音频）
3. **字体栈**：`scripts/port_hyperos4_assets.py --patch-font`（升级 `MiSans v4.009` + 2 个新增字体，净省 `8.49 MB`）
4. **系统图标**：`scripts/egmi_res_tool.py patch-icons`（`launcher.res` 30 个 + 21 个 `<app>.res` 原地替换，净省 `286 KB`）
5. **充电动画**：`scripts/port_hyperos4_assets.py --patch-charging`（57 帧 `480x480 -> 464x464` 重采样替换，净省 `3.32 MiB`）

---

## 8. 性能优化借用与 Canopus 注入 Rive 引擎可行性

### 8.1 高频 UI 图标零解压直读（`--uncompress-hot-ui`，已实现）
- **实测对比**：`o65m` `vela_app.bin` 中 **91.1%**（3,713 / 4,074）图像为软件 RLE 压缩（`cf=10 flags=0x0008`）；而 HyperOS 4 (`grasslte`) 将 **74.4%**（5,378 / 7,225）高频 UI 图像改为无压缩直读 I8（`cf=10 flags=0x0000`），避免滑桌面/切通知时的软件 `lv_rle_decompress()` CPU 与 PSRAM 抖动。
- **`o65m` 实现**：`scripts/egmi_res_tool.py patch-icons --uncompress-hot-ui` 可在原分区上限内将 `launcher.res`、`notifications.res`、`home.res` 全部 **66 个 `<=96px` 高频图标**转为 `cf=10 flags=0x0000`（实测 `vela_app.bin = 97,438,720 B`，仍比原厂小 `22,528 B`）。

### 8.2 通过 Canopus 注入 Rive 运行时的可行性评估
- **硬件底子超预期**：扫描 `o65m` `vela_ap.bin` 发现 XRING T1 固件**已内置完整的 Vivante `VG-Lite` 硬件 2.5D 矢量 GPU 驱动**（96 处 `lv_draw_vg_lite_*` 符号），支持硬件贝塞尔路径填充与渐变，但未编入 `thorvg` / `lv_draw_vector` / `rlottie` / Rive 运行时。
- **两条路线对比**：
  - **替换系统原生界面动画**：不划算——`o65m` 原生 App 无 `.riv` 加载逻辑，仅注入运行时不会生效。
  - **为 Canopus 生态构建独立 `rive_player` 模块**：技术上可行，可将开源 `rive-cpp` 对接到 `o65m` 现有的 `VG-Lite` 硬件渲染 API（无需携带数百 KB 软件光栅化器），但需静态链接精简 C++17 运行时（约 `150~300 KB`）并从 `vela_ap.bin` 导出 `vg_lite_*` 底层符号；适合未来开发自定义矢量动画表盘或高动效 Canopus 原生应用。
