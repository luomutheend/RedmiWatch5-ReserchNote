# REDMI Watch 5 eSIM (`o65m`) 魔改固件、Canopus 原生生态与 HRV 监测套件

> 基于 [sensen1234/RedmiWatch5-ReserchNote](https://github.com/sensen1234/RedmiWatch5-ReserchNote) 持续扩展与工程化维护（Apache-2.0）。
>
> \[!WARNING\]
> **适用设备与风险提示**：本仓库仅针对 **REDMI Watch 5 eSIM（代号 `miwear.watch.o65m`，固件版本 `3.110.078`）**。AP 补丁会修改已签名分区并破坏官方 AVB 校验，`--enable-canopus` 会放行 MPU Region 1 的 `XN/PXN` 位以支持原生模块动态加载。刷机存在变砖风险，操作前请务必确认机型与固件版本并做好回退准备；非信任网络下请勿长期启用调试桥。

## 一、项目整体现状（`v1.2.2`）

本项目围绕 **REDMI Watch 5 eSIM (`3.110.078`)** 构建了一套完整的定制固件与开源扩展生态，现已在物理设备完成长期实机验证与 GitHub Actions 自动化发布：

* **固件精简与系统增强**：由 Rust 打包引擎 `tools/o65m-pack` 对 `vela_ap.bin` / `vela_sensor.bin` 与 `/quickapp` ROMFS 做字节级精准修补，解除 20 个快应用/表盘上限（→ 256）与 350 MB 空间保留（→ 32 MB）、精简冗余预装、关闭 `onetrack` 遥测、保留 iOS 同步后的自制快应用，并提供可选的 **GNSS 海拔与 EPO 定位修复**。

* **开箱即用的 Canopus 原生模块生态**：预埋 Canopus Supervisor（`L2 0x43`）、Native Manager UI、`cpc_boot_init.wasm` 与零待机唤醒的商店桥接守护进程 `canopus_store_bridge.wasm`，支持直接在手表上通过 **Canopus 模块商店** 下载、校验并热装 C/Rust 原生插件。

* **两级防变砖安全模式与错峰启动（`v1.2.0+`）**：

  * **+30 秒错峰启动**：开机后优先保障系统与 Canopus 就绪，非核心后台（`hrv_daemon`、`canopus_store_bridge`）延后至开机第 45 秒启动，留出充足的 OronBox / 调试桥救砖缓冲窗口；

  * **单组件 + 全局三连重启熔断**：`canopus` 与 `hrv_daemon` 均具备 `.loading` 启动熔断；若任意组件导致连续 2 次在 90 秒内异常重启，第 3 次开机自动进入全局安全模式（`/tmp/.u_safe_mode`），**一次性跳过全部第三方组件**并记录 `/data/safe_mode.log`，确保手表以纯净原厂状态开机不断联、不变砖。

* **独立低功耗 HRV 监测体系（调试/定制版内置，日常版后续走商店安装）**：基于 WAMR（`iwasm`）运行的原生双通道 PPG 后台引擎 `hrv_daemon.wasm`（`25 Hz` `ppgd1+ppgd2` 相干融合 + 体动门控，默认**睡眠 8 分钟 / 日间 25 分钟**采样、按需开关心率传感器、息屏 `poll()` 零多余唤醒），搭配零后台薄 UI 快应用 `com.hrv.o65m` 与本地/Docker HRV 趋势看板。从 `v1.2.2` 起，仅带调试钩子的极客版与作者定制版（文件名含 `_hrv_`）预置 HRV；日常/精简/基础版均已去除 HRV 内置，后续统一通过 Canopus 模块商店按需安装。

* **流畅度与续航平衡**：提供原厂调频稳定版（`clean`）与带离线动态升频守护 `ui_boost.wasm`（v2.4，默认 eSIM 安全的 `500 MHz` 动态策略，息屏 `poll(-1)` 零唤醒）的极客版；配套 `cpu_freq` v1.3.1 模块在进入息屏或 AOD 时即时释放 `cpufreq_qos` 投票，杜绝短亮屏残留耗电。

* **完整 CI/CD 与双源分发**：每次打 `v*` 标签自动通过 `o65m-pack` 并行生成全部 9 个固件变体、HRV 与模块商店 `.rpk`、全部 `.canopus` 原生模块、Docker 镜像，并同步部署静态目录至 **Cloudflare Pages**（主源）与 **GitHub Releases**（备用源）。

## 二、普通用户快速上手

### 1. 选哪一个固件包？

前往本仓库的 [Releases 页面](https://github.com/xxvinciaxx/RedmiWatch5-ReserchNote/releases/latest) 下载对应 `.zip` 固件包（按需任选一个刷入即可）：

* **绝大多数用户推荐（稳妥省心日常版）**：`3.110.078_o65m_debloat_canopus_gnss_clean_mod.zip`

  包含系统精简 + Canopus 原生模块框架 + 模块商店桥接 + GNSS 修复，**100% 保留原厂 CPU 调频策略、无调试钩子且不内置 HRV 后台**，eSIM 稳定性与待机续航最稳（后续 HRV 将通过 Canopus 模块商店按需安装）。

* **折腾 / 追求极致流畅推荐（极客版，含内置 HRV）**：`3.110.078_o65m_hrv_debloat_canopus_gnss_mod.zip`

  在日常版基础上额外内置 `ui_boost` 动态升频守护、`boot.sh` 开机调试钩子及预置 HRV 后台引擎与快应用，可配合 `cpu_freq` 模块调节滑动流畅度，并支持 WAMR 反向终端调试。

<details>
<summary>查看全部 9 个固件变体对照表</summary>

| 固件包名 | 精简预装 | 内置 HRV | Canopus 生态 | GNSS 修复 | 调频 / 调试策略 | 适用场景 | 
| ----- | ----- | ----- | ----- | ----- | ----- | ----- | 
| `3.110.078_o65m_debloat_canopus_gnss_clean_mod.zip` | 是 | 否 | 是 | 是 | 原厂调频 / 无调试 | **首选日常版**：最稳、支持插件与 GPS 修复（不含 HRV 内置） | 
| `3.110.078_o65m_debloat_canopus_clean_mod.zip` | 是 | 否 | 是 | 否 | 原厂调频 / 无调试 | 日常稳定版（不需要 GNSS 补丁，不含 HRV 内置） | 
| `3.110.078_o65m_hrv_debloat_canopus_gnss_mod.zip` | 是 | 是 | 是 | 是 | 动态升频 + 调试钩子 | **全功能极客版**：需 UI 升频、调试与内置 HRV 后台 | 
| `3.110.078_o65m_hrv_canopus_gnss_mod.zip` | 否 | 是 | 是 | 是 | 动态升频 + 调试钩子 | **全功能保留原厂版**：需 UI 升频、调试、Canopus、GNSS 与内置 HRV，但保留全部原厂预装 | 
| `3.110.078_o65m_hrv_debloat_canopus_mod.zip` | 是 | 是 | 是 | 否 | 动态升频 + 调试钩子 | 极客版（不含 GNSS 补丁，内置 HRV 后台） | 
| `3.110.078_o65m_hrv_debloat_debug_mod.zip` | 是 | 是 | 否 | 否 | 动态升频 + 调试钩子 | 仅需精简 + 升频 + `boot.sh` 调试 + 内置 HRV，不用 Canopus | 
| `3.110.078_o65m_debloat_mod.zip` | 是 | 否 | 否 | 否 | 动态升频 / 无调试 | 仅需系统精简 + 滑动升频（不含 HRV 内置） | 
| `3.110.078_o65m_base_mod.zip` | 否 | 否 | 否 | 否 | 仅基础 AP 补丁 / 无调试 | 保留全部原厂预装快应用（不含 HRV 内置） | 
| `3.110.078_o65m_hrv_debloat_canopus_gnss_mod-private.zip` | 是 | 是 | 是 | 是 | 500MHz 动态升频 + 调试钩子 + 个人定制 | **作者按个人需求定制的开发版**（含骑行心率广播、设置顶栏与指南针快捷入口改动，不一定适合所有人） | 

</details>

### 2. 刷机后的日常使用要点

* **HRV 自动监测**：仅文件名带 `_hrv_` 的调试版与 `private` 版固件预装「HRV监测」快应用与后台原生引擎 `hrv_daemon.wasm`（开机第 45 秒自动启动，默认**睡眠 8 分钟 / 日间 25 分钟**采集，放置 `/data/no_hrv` 可临时关闭）。其余日常/精简/基础版本已去除 HRV 内置，后续将通过 Canopus 模块商店按需安装。

* **快应用与表盘安装**：可通过 OronBox / AstroBox 等第三方工具直接安装 Releases 中的 `.rpk` 快应用和自定义表盘（如 `vital_flow_cycling_hr_120917345996.bin`）。

* **紧急开关与安全模式**：如需临时停用单个组件，可在手表 `/data/` 放置 `/data/no_canopus`、`/data/no_canopus_store`、`/data/no_uiboost` 或 `/data/no_hrv` 并重启；若因异常导致连续 2 次在 90 秒内重启，第 3 次开机将自动进入安全模式并禁用全部第三方组件（日志见 `/data/safe_mode.log`）。

## 三、Canopus Store 模块商店使用与访问教程

**Canopus Store（「模块商店」，包名 `com.canopus.store`）** 是专为 `o65m` 打造的轻量级表端插件商店，配合预埋在固件中的原生桥接守护进程 `canopus_store_bridge.wasm`，让你无需连接电脑即可在手表上浏览、校验并一键安装/更新 Canopus 原生模块。

### 1. 前置准备

1. **刷入任意 `canopus` 版本固件**（例如推荐的 `3.110.078_o65m_debloat_canopus_gnss_clean_mod.zip` 或 `3.110.078_o65m_hrv_debloat_canopus_gnss_mod.zip`）。

   这类固件已在 `/quickapp/` 内预埋 Canopus Supervisor、静默引导器和 `canopus_store_bridge.wasm`（开机错峰自启且息屏零唤醒），无需任何命令行配置。

2. **安装模块商店快应用**：在 [Releases 页面](https://www.google.com/search?q=https://github.com/xxvinciaxx/RedmiWatch5-ReserchNote/releases/latest) 下载 `com.canopus.store.release.*.rpk`，使用 OronBox / AstroBox 安装到手表。

3. **保持手表联网**：确保手表已通过手机蓝牙网络共享（`bt-net`）或 eSIM 连通外网。

### 2. 表端操作步骤

1. 在手表应用列表打开 **「模块商店」**，顶部会显示当前下载源标识以及桥接器在线状态。

2. 点击顶部 **「刷新」**，商店会拉取最新模块清单并展示各模块的版本号、体积与本地安装状态。

3. 找到想安装的模块，点击安装/更新按钮：

   * 快应用会先下载 `.canopus` 包并执行纯 JS **SHA-256 完整性校验**；

   * 校验通过后自动交由 `canopus_store_bridge.wasm` 通过 `/dev/canopus` 完成原生安装、启用与激活，全程无需手动传输文件。

4. 安装完成后，可在手表的 **Canopus Manager** 中看到并打开对应原生模块。

### 3. 下载源说明与「源设置」

点击商店首页顶部的 **「源设置」** 可切换以下 3 种网络策略：

* **自动切换（推荐）**：优先走 **Cloudflare Pages** 主源（国内访问更稳定快速），失败时自动回退至 **GitHub Releases** 备用源。

* **仅 Cloudflare Pages**：仅使用静态 CDN 主源。

* **仅 GitHub Releases**：直接从本仓库的最新 Release 拉取清单与模块。

如果你希望在电脑或浏览器中直接查看当前在线模块清单，或用于自定义/镜像部署，可访问：

* **Cloudflare Pages 线上清单（主源）**：`https://canopus-store-o65m.pages.dev/manifest.json`

* **GitHub Releases 清单（备用源）**：`https://github.com/xxvinciaxx/RedmiWatch5-ReserchNote/releases/latest/download/canopus_manifest.json`

### 4. 当前已上架原生模块

| 模块 ID | 名称 | 当前版本 | 功能简介 | 固件要求 | 
| ----- | ----- | ----- | ----- | ----- | 
| `scrollbar` | 原生滚动条增强 | `v1.1.0` | 运行时按需解锁系统隐藏的原生 LVGL 滚动条，支持「自动淡出 / 常驻显示」与 TileView 开关 | 任意 `canopus` 固件 | 
| `cpu_freq` | CPU 频率控制 | `v1.3.1` | 表端切换 `200 / 250 / 333.3 / 500 MHz` 与 `动态 / 常驻` 策略（息屏/AOD 即时释放 QoS 投票防漏电；`333 MHz` 仅建议关闭 eSIM 时使用） | 需含 `ui_boost` 的 `canopus` 固件 | 
| `video_player` | 硬件视频播放器 | `v1.0.8` | 调用 Hantro x170 硬解与 VG-Lite 播放 H.264/AAC 视频，支持经蓝牙网络从电脑拉流（配 [serve_video.py](https://www.google.com/search?q=canopus/modules/video-player-o65m/serve_video.py)） | 任意 `canopus` 固件 | 

> **备选手动安装方式**：如果不通过手表端「模块商店」，也可以直接从 Releases 下载对应 `.canopus` 文件，通过 **OronBox / AstroBox** 或 `canopus-push` 手动推送安装。

## 四、HRV 趋势看板一键部署（可选）

使用 Docker 在局域网电脑、NAS 或软路由上启动数据接收端（`:8765`）与零依赖 HRV 趋势看板（`:8766`）：

```
mkdir -p hrv-server/exports && cd hrv-server
curl -fsSLO https://raw.githubusercontent.com/xxvinciaxx/RedmiWatch5-ReserchNote/main/deploy/hrv-server/docker-compose.yml
docker compose up -d

```

* 浏览器打开 `http://<服务器IP>:8766`，即可查看个人 `lnRMSSD` 稳态正常带、恢复准备度评分（`0–100`）、整夜修复斜率、24 小时昼夜节律，以及逐搏 **RR 折线图、Poincaré 散点图与 12s 去基线 PPG 脉搏波**。

* 在手表 **「HRV监测 → 历史 → 导出」** 中填入服务器局域网 IP（端口 `8765`），即可通过手机蓝牙网络共享一键增量同步数据。

> macOS / Windows Docker Desktop 用户请在 `docker-compose.yml` 中注释 `network_mode: host`，并取消注释 `ports: ["8765:8765", "8766:8766"]`。

## 五、核心技术架构（面向开发者）

1. **Rust 极速固件打包引擎（[tools/o65m-pack/](https://www.google.com/search?q=tools/o65m-pack/)）**

   CI 生产环境主力打包器，基于 `rayon` 并行修补 `vela_ap.bin` / `vela_sensor.bin` / `vela_quickapp.bin` 并零拷贝重组全部 8 个 OTA `.zip` 变体，内建 `genromfs -a 512` 校验与 NuttX NSH `u.sh` 两级防变砖脚本生成。

2. **AP / Sensor 精准补丁与 ROMFS 脚本（[scripts/patch_o65m_3110078.py](https://www.google.com/search?q=scripts/patch_o65m_3110078.py) & [scripts/patch_quickapp_romfs.py](https://www.google.com/search?q=scripts/patch_quickapp_romfs.py)）**

   与 `o65m-pack` 保持同步的零依赖纯 Python 参考实现：快应用与表盘上限 `20 → 256`、空间保留 `350 MB → 32 MB`、`sensor_ppgd` 裸 FIFO 映射至 `subscribeHumidity()`、解除 `music_timeout_cb` 60s 强杀、保留 iOS 同步自制应用、WAMR 多实例安全修复（保护 `/etc/ofonod.aot` 与 eSIM）、禁用 `onetrack` 遥测、可选 `--enable-canopus`（清除 `xr_mpu_init @ 0x60f5e2d4` Region 1 `XN+PXN`）、`--fix-gnss-altitude` / `--fix-gnss-epo` 与 `--enable-boot-hook`；ROMFS 精简 17 个轻应用与 3 个冗余包（节省 \~6.49 MB）。

3. **无调试口下的 WAMR 原生引擎与调试桥（[debug_bridge/](https://www.google.com/search?q=debug_bridge/)）**

   利用固件内置 `iwasm` 导出的 691 个原生 C/POSIX/Socket/`posix_spawn`/`insmod` 符号，实现：

   * `hrv_daemon.wasm`：双通道 PPG 相干融合后台引擎，所有 uORB 读取均带硬上限与 `poll()` 连续唤醒退避，息屏精准休眠至下次采集时刻；

   * `ui_boost.wasm`（v2.4）：基于 `/dev/uorb/screen_status0` 的息屏零唤醒动态调频守护；

   * `canopus_store_bridge.wasm`：监听快应用暂存目录并经 `/dev/canopus` CPC2 协议完成原生安装激活；

   * `debug_agent.wasm` + [debug_server.py](https://www.google.com/search?q=debug_bridge/debug_server.py)：经 `bt-net` 主动出站的反向 TCP `ap>` root NuttX 终端。

4. **Canopus `o65m` 原生模块开发（[canopus/](https://www.google.com/search?q=canopus/)）**

   上游移植分支见 [xxvinciaxx/Canopus (feat/o65m)](https://www.google.com/search?q=https://github.com/xxvinciaxx/Canopus/tree/feat/o65m)。本仓库提供 C 与 `#![no_std]` Rust 模板、硬件视频播放器（运行时 MPU `R1/R7/R8/R15` 无损切片提供 Non-Cacheable VPU 堆）及完整模块开发规范。

## 六、本地源码构建与测试

```
# 1. 使用 Rust 打包引擎一次构建并校验全部 8 个固件变体（推荐）
cd tools/o65m-pack && cargo test && cargo build --release && cd ../..

# 2. 或使用 Python 脚本单独生成基础版 / 精简版固件
python3 scripts/patch_o65m_3110078.py /path/to/3.110.078.zip --all -o 3.110.078_o65m_base_mod.zip
python3 scripts/patch_quickapp_romfs.py 3.110.078_o65m_base_mod.zip \
  --debloat --inject-ui-boost debug_bridge/ui_boost.wasm \
  -o 3.110.078_o65m_debloat_mod.zip

# 3. 生成「活力骑行」快捷键表盘
python3 scripts/patch_watchface_cycling_hr.py --from-firmware /path/to/3.110.078.zip --new-id 120917345996 -o vital_flow_cycling_hr_120917345996.bin

# 4. 运行 Python 与前端单元测试
python3 -m unittest discover -s scripts -p "test_*.py" -v
cd hrv_quickapp && npm test
cd ../canopus_store && npm test

# 5. 启动宿主机 HTTP 一键下发（:9998）+ 反向 TCP 调试控制台（:9999）
python3 debug_bridge/debug_server.py --host 0.0.0.0 --port 9999 --stage-port 9998 --keepalive 5

```

## 七、仓库目录与文档索引

* [tools/o65m-pack/](https://www.google.com/search?q=tools/o65m-pack/)：Rust 并行固件修补与 ROMFS 打包引擎（CI 主力构建工具）

* [canopus/](https://www.google.com/search?q=canopus/)：实机验证版 `canopus_supervisor.elf`、`manager_icon.bin`，以及全部原生模块源码（[scrollbar-o65m](https://www.google.com/search?q=canopus/modules/scrollbar-o65m/)、[cpu-freq-o65m](https://www.google.com/search?q=canopus/modules/cpu-freq-o65m/)、[video-player-o65m](https://www.google.com/search?q=canopus/modules/video-player-o65m/)）与 [rust-o65m 模板](https://www.google.com/search?q=canopus/templates/rust-o65m/)

* [canopus_store/](https://www.google.com/search?q=canopus_store/)：手表端「模块商店」快应用（`com.canopus.store`）源码与单测

* [hrv_quickapp/](https://www.google.com/search?q=hrv_quickapp/)：零后台薄 UI HRV 监测快应用（`com.hrv.o65m`）源码与 `node --test` 单测

* [debug_bridge/](https://www.google.com/search?q=debug_bridge/)：WAMR 原生守护进程与工具源码（`hrv_daemon.c`、`ui_boost.c`、`canopus_store_bridge.c`、`cpc_boot_init.c`、`debug_agent.c`）、宿主机控制台及 `boot.sh.example`

* [scripts/](https://www.google.com/search?q=scripts/)：Python 固件补丁、`/quickapp` ROMFS 打包参考实现、表盘生成、Canopus Store 清单构建与 HRV 看板后端脚本

* [dashboard/](https://www.google.com/search?q=dashboard/) & [deploy/hrv-server/](https://www.google.com/search?q=deploy/hrv-server/)：离线 HRV 趋势看板前端与多架构 Docker Compose 配置

* [docs/CANOPUS_O65M_MODULE_DEV_GUIDE.md](https://www.google.com/search?q=docs/CANOPUS_O65M_MODULE_DEV_GUIDE.md) & [AGENTS.md](AGENTS.md)：`o65m` Canopus 原生模块开发指南与工程约束

* [patch_rmw5.py](https://www.google.com/search?q=patch_rmw5.py)：原上游基础补丁脚本

* [analysis/](https://www.google.com/search?q=analysis/)：逆向分析与工程排障笔记

  * [CANOPUS-O65M-BRINGUP.md](https://www.google.com/search?q=analysis/CANOPUS-O65M-BRINGUP.md)：Canopus `o65m` 实机移植、MPU `XN/PXN`、`insmod ET_REL` 与 ABI 适配记录

  * [VIDEO-PLAYER-O65M.md](https://www.google.com/search?q=analysis/VIDEO-PLAYER-O65M.md)：H.264/AAC 硬解播放器逆向、MPU Non-Cacheable 动态切片与 `mediad` 死锁修复

  * [QUICKAPP-ROMFS-DEBLOAT.md](https://www.google.com/search?q=analysis/QUICKAPP-ROMFS-DEBLOAT.md)：`/quickapp` 分区结构、冗余包清理、RPK 预埋与 `onetrack` 禁用

  * [NATIVE-DEBUG-AND-WAMR.md](https://www.google.com/search?q=analysis/NATIVE-DEBUG-AND-WAMR.md)：117 个 builtin 清单、`bt-net` 调试通道与 WAMR 691 原生符号 ABI

  * [RECOVERY-AND-BOOT-ARCHITECTURE.md](https://www.google.com/search?q=analysis/RECOVERY-AND-BOOT-ARCHITECTURE.md)：`o65m` 启动链、`user/factory` 双槽、`ota_recovery.sh` 验签退出及零售机 Recovery 不可用原因分析

  * [CURRENT-FIRMWARE-SENSOR-ACCESS.md](https://www.google.com/search?q=analysis/CURRENT-FIRMWARE-SENSOR-ACCESS.md) / [HEALTH-SENSOR-INTERFACES.md](https://www.google.com/search?q=analysis/HEALTH-SENSOR-INTERFACES.md)

  * [QUICKAPP-BRIDGE.md](https://www.google.com/search?q=analysis/QUICKAPP-BRIDGE.md) / [QUICKAPP-CAPTURE-STARTUP.md](https://www.google.com/search?q=analysis/QUICKAPP-CAPTURE-STARTUP.md) / [CAPTURE-NORMAL-MODE.md](https://www.google.com/search?q=analysis/CAPTURE-NORMAL-MODE.md)

  * [AP-PATCH-ACCEPTANCE-RECOVERY.md](https://www.google.com/search?q=analysis/AP-PATCH-ACCEPTANCE-RECOVERY.md) / [LOADING-OPTIONS.md](https://www.google.com/search?q=analysis/LOADING-OPTIONS.md)