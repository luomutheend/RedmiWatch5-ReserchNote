# REDMI Watch 5 eSIM (`o65m`) 魔改固件、Canopus 原生生态与 HRV 监测套件

> 基于 [sensen1234/RedmiWatch5-ReserchNote](https://github.com/sensen1234/RedmiWatch5-ReserchNote) 持续扩展与工程化维护（Apache-2.0）。
>
> [!WARNING]
> **适用设备与风险提示**：本仓库仅针对 **REDMI Watch 5 eSIM（代号 `miwear.watch.o65m`，固件版本 `3.110.078`）**。AP 补丁会修改已签名分区并破坏官方 AVB 校验，`--enable-canopus` 会放行 MPU Region 1 的 `XN/PXN` 位以支持原生模块动态加载。刷机存在变砖风险，操作前请务必确认机型与固件版本并做好回退准备；非信任网络下请勿长期启用调试桥。

---

## 一、项目整体现状（`v1.1.2`）

本项目围绕 **REDMI Watch 5 eSIM (`3.110.078`)** 构建了一套完整的定制固件与开源扩展生态，现已在物理设备完成长期实机验证与 GitHub Actions 自动化发布：

- **固件精简与系统增强**：字节级精准修补 `vela_ap.bin` / `vela_sensor.bin` 与 `/quickapp` ROMFS，解除 20 个快应用/表盘上限（→ 256）与 350 MB 空间保留（→ 32 MB）、精简冗余预装、关闭 `onetrack` 遥测、保留 iOS 同步后的自制快应用，并提供可选的 **GNSS 海拔与 EPO 定位修复**。
- **开箱即用的 Canopus 原生模块生态**：预埋 Canopus Supervisor（`L2 0x43`）、Native Manager UI、`cpc_boot_init.wasm` 与零待机唤醒的商店桥接守护进程 `canopus_store_bridge.wasm`，支持直接在手表上通过 **Canopus 模块商店** 下载、校验并热装 C/Rust 原生插件。
- **独立低功耗 HRV 监测体系**：基于固件内置 WAMR（`iwasm`）运行的原生双通道 PPG 后台引擎 `hrv_daemon.wasm`（`25 Hz` `ppgd1+ppgd2` 相干融合 + 体动门控，默认**睡眠 8 分钟 / 日间 25 分钟**采样、按需开关心率传感器、息屏零多余唤醒），搭配零后台薄 UI 快应用 `com.hrv.o65m` 与本地/Docker HRV 趋势看板。
- **流畅度与续航平衡**：提供原厂调频稳定版（`clean`）与带离线动态升频守护 `ui_boost.wasm`（v2.4，默认 eSIM 安全的 `500 MHz` 动态策略，息屏 `poll(-1)` 零唤醒）的全功能版；配套 `cpu_freq` v1.3.1 模块在进入息屏或 AOD 时即时释放 `cpufreq_qos` 投票，杜绝短亮屏残留耗电。
- **完整 CI/CD 与双源分发**：每次打 `v*` 标签自动编译全部 8 个固件变体、HRV 与模块商店 `.rpk`、全部 `.canopus` 原生模块、Docker 镜像，并同步部署静态目录至 **Cloudflare Pages**（主源）与 **GitHub Releases**（备用源）。

---

## 二、普通用户快速上手

### 1. 选哪一个固件包？

前往本仓库的 [Releases 页面](https://github.com/xxvinciaxx/RedmiWatch5-ReserchNote/releases/latest) 下载对应 `.zip` 固件包（按需任选一个刷入即可）：

- **绝大多数用户推荐（稳妥省心日常版）**：`3.110.078_o65m_hrv_debloat_canopus_gnss_clean_mod.zip`  
  包含系统精简 + Canopus 原生模块框架 + 模块商店桥接 + GNSS 修复，**100% 保留原厂 CPU 调频策略且无调试钩子**，eSIM 稳定性与待机续航最稳。
- **折腾 / 追求极致流畅推荐（全功能极客版）**：`3.110.078_o65m_hrv_debloat_canopus_gnss_mod.zip`  
  在日常版基础上额外内置 `ui_boost` 动态升频守护与 `boot.sh` 开机钩子，可配合 `cpu_freq` 模块调节滑动流畅度，并支持 WAMR 反向终端调试。

<details>
<summary>查看全部 8 个固件变体对照表</summary>

| 固件包名 | 精简 & HRV | Canopus 生态 | GNSS 修复 | 调频 / 调试策略 | 适用场景 |
| :--- | :---: | :---: | :---: | :--- | :--- |
| `3.110.078_o65m_hrv_debloat_canopus_gnss_clean_mod.zip` | 是 | 是 | 是 | 原厂调频 / 无调试 | **首选日常版**：稳定省电、支持插件与 GPS 修复 |
| `3.110.078_o65m_hrv_debloat_canopus_clean_mod.zip` | 是 | 是 | 否 | 原厂调频 / 无调试 | 日常稳定版（不需要 GNSS 补丁） |
| `3.110.078_o65m_hrv_debloat_canopus_gnss_mod.zip` | 是 | 是 | 是 | 动态升频 + 调试钩子 | **全功能极客版**：需 UI 升频、调频模块或调试 |
| `3.110.078_o65m_hrv_debloat_canopus_mod.zip` | 是 | 是 | 否 | 动态升频 + 调试钩子 | 全功能版（不含 GNSS 补丁） |
| `3.110.078_o65m_hrv_debloat_debug_mod.zip` | 是 | 否 | 否 | 动态升频 + 调试钩子 | 仅需精简 + 升频 + `boot.sh` 调试，不用 Canopus |
| `3.110.078_o65m_hrv_debloat_mod.zip` | 是 | 否 | 否 | 动态升频 / 无调试 | 仅需系统精简 + HRV + 滑动升频 |
| `3.110.078_o65m_hrv_mod.zip` | 否 | 否 | 否 | 仅基础 AP 补丁 + HRV 后台 | 保留全部原厂预装快应用 |
| `3.110.078_o65m_hrv_debloat_canopus_gnss_mod-private.zip` | 是 | 是 | 是 | 500MHz 动态升频 + 调试钩子 + 个人定制 | **作者按个人需求定制的开发版**（含骑行心率广播、设置顶栏与指南针快捷入口改动，不一定适合所有人） |

</details>

### 2. 刷机后的日常使用要点

- **HRV 自动监测**：所有 `debloat` 固件已预装「HRV监测」快应用与后台原生引擎 `hrv_daemon.wasm`，刷机开机后自动以**睡眠 8 分钟 / 日间 25 分钟**频率采集，无需常驻快应用页面。如需临时关闭后台采集，在 `/data/no_hrv` 放置任意文件即可。
- **快应用与表盘安装**：可通过 AstroBox 等第三方工具直接安装 Releases 中的 `.rpk` 快应用和自定义表盘（如 `vital_flow_cycling_hr_120917345996.bin`）。
- **安全开关**：若需临时停用 Canopus 或动态升频，只需在手表放置 `/data/no_canopus` 或 `/data/no_uiboost` 并重启即可回退。

---

## 三、Canopus Store 模块商店使用与访问教程

**Canopus Store（「模块商店」，包名 `com.canopus.store`）** 是专为 `o65m` 打造的轻量级表端插件商店，配合预埋在固件中的原生桥接守护进程 `canopus_store_bridge.wasm`，让你无需连接电脑即可在手表上浏览、校验并一键安装/更新 Canopus 原生模块。

### 1. 前置准备

1. **刷入任意 `canopus` 版本固件**（例如推荐的 `3.110.078_o65m_hrv_debloat_canopus_gnss_clean_mod.zip` 或 `..._canopus_gnss_mod.zip`）。  
   这类固件已在 `/quickapp/` 内预埋 Canopus Supervisor、静默引导器和 `canopus_store_bridge.wasm`（开机自启且息屏零唤醒），无需任何命令行配置。
2. **安装模块商店快应用**：在 [Releases 页面](https://github.com/xxvinciaxx/RedmiWatch5-ReserchNote/releases/latest) 下载 `com.canopus.store.release.*.rpk`，使用 AstroBox 安装到手表。
3. **保持手表联网**：确保手表已通过手机蓝牙网络共享（`bt-net`）或 eSIM 连通外网。

### 2. 表端操作步骤

1. 在手表应用列表打开 **「模块商店」**，顶部会显示当前下载源标识以及桥接器在线状态。
2. 点击顶部 **「刷新」**，商店会拉取最新模块清单并展示各模块的版本号、体积与本地安装状态。
3. 找到想安装的模块，点击安装/更新按钮：
   - 快应用会先下载 `.canopus` 包并执行纯 JS **SHA-256 完整性校验**；
   - 校验通过后自动交由 `canopus_store_bridge.wasm` 通过 `/dev/canopus` 完成原生安装、启用与激活，全程无需手动传输文件。
4. 安装完成后，可在手表的 **Canopus Manager** 中看到并打开对应原生模块。

### 3. 下载源说明与「源设置」

点击商店首页顶部的 **「源设置」** 可切换以下 3 种网络策略：

- **自动切换（推荐）**：优先走 **Cloudflare Pages** 主源（国内访问更稳定快速），失败时自动回退至 **GitHub Releases** 备用源。
- **仅 Cloudflare Pages**：仅使用静态 CDN 主源。
- **仅 GitHub Releases**：直接从本仓库的最新 Release 拉取清单与模块。

如果你希望在电脑或浏览器中直接查看当前在线模块清单，或用于自定义/镜像部署，可访问：

- **Cloudflare Pages 线上清单（主源）**：`https://canopus-store-o65m.pages.dev/manifest.json`
- **GitHub Releases 清单（备用源）**：`https://github.com/xxvinciaxx/RedmiWatch5-ReserchNote/releases/latest/download/canopus_manifest.json`

### 4. 当前已上架原生模块

| 模块 ID | 名称 | 当前版本 | 功能简介 | 固件要求 |
| :--- | :--- | :---: | :--- | :--- |
| `scrollbar` | 原生滚动条增强 | `v1.1.0` | 运行时按需解锁系统隐藏的原生 LVGL 滚动条，支持「自动淡出 / 常驻显示」与 TileView 开关 | 任意 `canopus` 固件 |
| `cpu_freq` | CPU 频率控制 | `v1.3.1` | 表端切换 `200 / 250 / 333.3 / 500 MHz` 与 `动态 / 常驻` 策略（息屏/AOD 即时释放 QoS 投票防漏电；`333 MHz` 仅建议关闭 eSIM 时使用） | 需含 `ui_boost` 的 `canopus` 固件 |
| `video_player` | 硬件视频播放器 | `v1.0.8` | 调用 Hantro x170 硬解与 VG-Lite 播放 H.264/AAC 视频，支持经蓝牙网络从电脑拉流（配 [serve_video.py](canopus/modules/video-player-o65m/serve_video.py)） | 任意 `canopus` 固件 |

> **备选手动安装方式**：如果不通过手表端「模块商店」，也可以直接从 Releases 下载对应 `.canopus` 文件，通过 **AstroBox** 或 `canopus-push` 手动推送安装。

---

## 四、HRV 趋势看板一键部署（可选）

使用 Docker 在局域网电脑、NAS 或软路由上启动数据接收端（`:8765`）与零依赖 HRV 趋势看板（`:8766`）：

```bash
mkdir -p hrv-server/exports && cd hrv-server
curl -fsSLO https://raw.githubusercontent.com/xxvinciaxx/RedmiWatch5-ReserchNote/main/deploy/hrv-server/docker-compose.yml
docker compose up -d
```

- 浏览器打开 `http://<服务器IP>:8766`，即可查看个人 `lnRMSSD` 稳态正常带、恢复准备度评分（`0–100`）、整夜修复斜率、24 小时昼夜节律，以及逐搏 **RR 折线图、Poincaré 散点图与 12s 去基线 PPG 脉搏波**。
- 在手表 **「HRV监测 → 历史 → 导出」** 中填入服务器局域网 IP（端口 `8765`），即可通过手机蓝牙网络共享一键增量同步数据。

> macOS / Windows Docker Desktop 用户请在 `docker-compose.yml` 中注释 `network_mode: host`，并取消注释 `ports: ["8765:8765", "8766:8766"]`。

---

## 五、核心技术架构（面向开发者）

1. **AP / Sensor 精准补丁（[scripts/patch_o65m_3110078.py](scripts/patch_o65m_3110078.py)）**  
   基于字节校验对 `vela_ap.bin` / `vela_sensor.bin` 做最小化修补，不破坏分区布局：快应用与表盘上限 `20 → 256`、空间保留 `350 MB → 32 MB`、`sensor_ppgd` 裸 FIFO 映射至 `subscribeHumidity()`、解除 `music_timeout_cb` 60s 强杀、保留 iOS 同步自制应用、WAMR 多实例安全修复（保护 `/etc/ofonod.aot` 与 eSIM）、禁用 `onetrack` 遥测、可选 `--enable-canopus`（清除 `xr_mpu_init @ 0x60f5e2d4` Region 1 `XN+PXN`）、`--fix-gnss-altitude` / `--fix-gnss-epo` 与 `--enable-boot-hook`。
2. **`/quickapp` ROMFS 精简与预埋（[scripts/patch_quickapp_romfs.py](scripts/patch_quickapp_romfs.py)）**  
   零依赖纯 Python `genromfs -a 512` 解包/重打包与完整性校验工具，支持清理冗余旧包、精简 17 个轻应用（节省 ~6.49 MB）、注入自制 `.rpk` 及全部 WAMR 守护进程（`hrv_daemon.wasm`、`ui_boost.wasm`、`cpc_boot_init.wasm`、`canopus_store_bridge.wasm`）与 Canopus 运行时资产。
3. **无调试口下的 WAMR 原生引擎与调试桥（[debug_bridge/](debug_bridge/)）**  
   利用固件内置 `iwasm` 导出的 691 个原生 C/POSIX/Socket/`posix_spawn`/`insmod` 符号，实现：
   - `hrv_daemon.wasm`：双通道 PPG 相干融合后台引擎，息屏 `poll()` 精准休眠至下次采集时刻；
   - `ui_boost.wasm`（v2.4）：基于 `/dev/uorb/screen_status0` 的息屏零唤醒动态调频守护；
   - `canopus_store_bridge.wasm`：监听快应用暂存目录并经 `/dev/canopus` CPC2 协议完成原生安装激活；
   - `debug_agent.wasm` + [debug_server.py](debug_bridge/debug_server.py)：经 `bt-net` 主动出站的反向 TCP `ap>` root NuttX 终端。
4. **Canopus `o65m` 原生模块开发（[canopus/](canopus/)）**  
   上游移植分支见 [xxvinciaxx/Canopus (`feat/o65m`)](https://github.com/xxvinciaxx/Canopus/tree/feat/o65m)。本仓库提供 C 与 `#![no_std]` Rust 模板、硬件视频播放器（运行时 MPU `R1/R7/R8/R15` 无损切片提供 Non-Cacheable VPU 堆）及完整模块开发规范。

---

## 六、本地源码构建与测试

```bash
# 1. 生成 AP-only 魔改固件（按需追加 --enable-boot-hook --enable-canopus --fix-gnss-altitude --fix-gnss-epo）
python3 scripts/patch_o65m_3110078.py /path/to/3.110.078.zip --all -o 3.110.078_o65m_hrv_mod.zip

# 2. 精简 /quickapp 并预埋 HRV 快应用与离线 UI Boost 守护
python3 scripts/patch_quickapp_romfs.py 3.110.078_o65m_hrv_mod.zip \
  --debloat --inject com.hrv.o65m.release.*.rpk \
  --inject-ui-boost debug_bridge/ui_boost.wasm \
  -o 3.110.078_o65m_hrv_debloat_mod.zip

# 3. 生成「活力骑行」快捷键表盘
python3 scripts/patch_watchface_cycling_hr.py --from-firmware /path/to/3.110.078.zip --new-id 120917345996 -o vital_flow_cycling_hr_120917345996.bin

# 4. 运行单元测试
python3 -m unittest discover -s scripts -p "test_*.py" -v
cd hrv_quickapp && npm test
cd ../canopus_store && npm test

# 5. 启动宿主机 HTTP 一键下发（:9998）+ 反向 TCP 调试控制台（:9999）
python3 debug_bridge/debug_server.py --host 0.0.0.0 --port 9999 --stage-port 9998 --keepalive 5
```

---

## 七、仓库目录与文档索引

- [canopus/](canopus/)：实机验证版 `canopus_supervisor.elf`、`manager_icon.bin`，以及全部原生模块源码（[scrollbar-o65m](canopus/modules/scrollbar-o65m/)、[cpu-freq-o65m](canopus/modules/cpu-freq-o65m/)、[video-player-o65m](canopus/modules/video-player-o65m/)）与 [rust-o65m 模板](canopus/templates/rust-o65m/)
- [canopus_store/](canopus_store/)：手表端「模块商店」快应用（`com.canopus.store`）源码与单测
- [hrv_quickapp/](hrv_quickapp/)：零后台薄 UI HRV 监测快应用（`com.hrv.o65m`）源码与 `node --test` 单测
- [debug_bridge/](debug_bridge/)：WAMR 原生守护进程与工具源码（`hrv_daemon.c`、`ui_boost.c`、`canopus_store_bridge.c`、`cpc_boot_init.c`、`debug_agent.c`）、宿主机控制台及 `boot.sh.example`
- [scripts/](scripts/)：固件补丁、`/quickapp` ROMFS 打包、表盘生成、Canopus Store 清单构建与 HRV 看板后端脚本
- [dashboard/](dashboard/) & [deploy/hrv-server/](deploy/hrv-server/)：离线 HRV 趋势看板前端与多架构 Docker Compose 配置
- [docs/CANOPUS_O65M_MODULE_DEV_GUIDE.md](docs/CANOPUS_O65M_MODULE_DEV_GUIDE.md) & [AGENTS.md](AGENTS.md)：`o65m` Canopus 原生模块开发指南与工程约束
- [patch_rmw5.py](patch_rmw5.py)：原上游基础补丁脚本
- [analysis/](analysis/)：逆向分析与工程排障笔记
  - [CANOPUS-O65M-BRINGUP.md](analysis/CANOPUS-O65M-BRINGUP.md)：Canopus `o65m` 实机移植、MPU `XN/PXN`、`insmod ET_REL` 与 ABI 适配记录
  - [VIDEO-PLAYER-O65M.md](analysis/VIDEO-PLAYER-O65M.md)：H.264/AAC 硬解播放器逆向、MPU Non-Cacheable 动态切片与 `mediad` 死锁修复
  - [QUICKAPP-ROMFS-DEBLOAT.md](analysis/QUICKAPP-ROMFS-DEBLOAT.md)：`/quickapp` 分区结构、冗余包清理、RPK 预埋与 `onetrack` 禁用
  - [NATIVE-DEBUG-AND-WAMR.md](analysis/NATIVE-DEBUG-AND-WAMR.md)：117 个 builtin 清单、`bt-net` 调试通道与 WAMR 691 原生符号 ABI
  - [CURRENT-FIRMWARE-SENSOR-ACCESS.md](analysis/CURRENT-FIRMWARE-SENSOR-ACCESS.md) / [HEALTH-SENSOR-INTERFACES.md](analysis/HEALTH-SENSOR-INTERFACES.md)
  - [QUICKAPP-BRIDGE.md](analysis/QUICKAPP-BRIDGE.md) / [QUICKAPP-CAPTURE-STARTUP.md](analysis/QUICKAPP-CAPTURE-STARTUP.md) / [CAPTURE-NORMAL-MODE.md](analysis/CAPTURE-NORMAL-MODE.md)
  - [RECOVERY-AND-BOOT-ARCHITECTURE.md](analysis/RECOVERY-AND-BOOT-ARCHITECTURE.md)：`o65m` 启动链、`user/factory` 双槽、`ota_recovery.sh` 验签退出及零售机 Recovery 不可用原因分析
  - [AP-PATCH-ACCEPTANCE-RECOVERY.md](analysis/AP-PATCH-ACCEPTANCE-RECOVERY.md) / [LOADING-OPTIONS.md](analysis/LOADING-OPTIONS.md)
