# REDMI Watch 5 eSIM (`o65m`) 逆向研究、魔改固件、快应用精简/预埋、WAMR 网络调试与 HRV 分析看板

> **刷机与安全提示**：本仓库 AP 补丁会修改已签名分区并破坏官方 AVB 校验（在部分开启强制验签的设备上可能存在变砖风险，刷机前请确认回退路径）；`--enable-canopus` 会清除 MPU Region 1 的 `XN/PXN` 位以允许 `insmod` 动态模块执行，属于为原生开发做的安全权衡，请勿在非信任网络长期启用调试桥。

> 基于 [sensen1234/RedmiWatch5-ReserchNote](https://github.com/sensen1234/RedmiWatch5-ReserchNote) 继续深入研究与扩展（Apache-2.0）。
> [!WARNING]
> 本项目仅针对 **REDMI Watch 5 eSIM (`miwear.watch.o65m`，固件 `3.110.078`)**。刷机及原生调试均存在风险，请先核对设备型号与固件版本并自行承担风险。

---
> [!NOTE]
> **实机验证状态（2026-12-14）**：
> - **HRV 与原生调试**：`v0.9.5` 已在物理设备 **REDMI Watch 5 eSIM (`o65m`)** 上完成冷启与后台独立运行实机验证：原生 WAMR 双通道 HRV 后台引擎 [hrv_daemon.wasm](debug_bridge/hrv_daemon.wasm)（`25 Hz` `ppgd1+ppgd2` 相干对齐融合）由 `--enable-boot-hook` 的 [boot.sh.example](debug_bridge/boot.sh.example) 开机自启常驻，搭配零后台薄 UI 快应用 `v1.0.0`（`com.hrv.o65m` 关闭页面后即退出后台进程，仅留 `hrv_daemon.wasm` 以 `0.0%` CPU 待机），并同步验证离线动态 **333.3 MHz / 750 mV** UI Boost 及 `bt-net` 交互式 `ap>` root NuttX 终端（详见 [analysis/NATIVE-DEBUG-AND-WAMR.md](analysis/NATIVE-DEBUG-AND-WAMR.md)）。
> - **Canopus 原生模块生态**：已在实机成功跑通 **Canopus Supervisor (`L2 0x43`) + Native Manager UI + `ui_demo`** 全链路（`insmod` `ET_REL`、`pmconfig stay normal` + MPU Region 1 `XN/PXN` 放行、AstroBox 识别与单次 `+1` 交互正常），移植代码见 [xxvinciaxx/Canopus (`feat/o65m`)](https://github.com/xxvinciaxx/Canopus/tree/feat/o65m)，详细排障记录见 [analysis/CANOPUS-O65M-BRINGUP.md](analysis/CANOPUS-O65M-BRINGUP.md)。
> 日常使用推荐 `3.110.078_o65m_hrv_debloat_mod.zip`（若需保留全部原厂预装快应用可选 `3.110.078_o65m_hrv_mod.zip`）；
> 需要原生 `ap>` 调试终端时刷入 `3.110.078_o65m_hrv_debloat_debug_mod.zip`；需要 **免手动安装开箱即用 Canopus 原生模块生态**（已预埋 `supervisor.elf`、`manager_icon.bin`、`cpc_boot_init.wasm` 并解除深睡 MPU 限制）时刷入 `3.110.078_o65m_hrv_debloat_canopus_mod.zip`。
## 一、核心成果总览

1. **AP 魔改固件（[scripts/patch_o65m_3110078.py](scripts/patch_o65m_3110078.py)）**  
   仅对 `vela_ap.bin` 做字节校验常量/指令级精准补丁，不改动分区布局及其余 32 个包内文件：
   - 解除快应用与表盘 **20 个数量上限 → 256 个**，释放 **350 MB 空间保留 → 32 MB**（`--space-limit`）
   - 原生 PPG 裸通路 `sensor_ppgd`（`0x61213018`）映射至 `subscribeHumidity()`，一次返回全部 24 B FIFO 样本并锁频 25/50 Hz
   - 后台快应用保活：禁用 `music_timeout_cb` 60s 强杀，息屏后持续维持 JS 定时器（支持夜间 5 分钟 / 清醒 15 分钟自动采样）
   - 保留 iOS Mi Fitness 配对同步后安装的自制快应用（禁止官方同步清理用户快应用）
   - 「心率广播」置顶到设置菜单首位且跳过二次确认弹窗；表盘「指南针」控件槽位（`0x18`）重定向至「心率广播」
   - LVGL 滑动/拖拽交互响应与惯性阻尼微调
   - **离线动态 333.3 MHz UI 流畅度加速**（`--enable-ui-boost`，已纳入 `--all`）：实机 `/proc/fb` + `/proc/gpu` + `/proc/dvfs` 定位确认原厂非表盘列表卡顿根因为触控/UI 全程未向 DVFS 投票、CPU 锁在 `200 MHz (650 mV)`；经实机对比 `200 / 250 / 333.3 / 500 MHz` 后，通过 `rcS` 引导 `/quickapp/u.sh` 拉起轻量 WAMR 守护 [ui_boost.wasm](debug_bridge/ui_boost.wasm)（~4.5 KB）：亮屏检测到连续刷帧动画时瞬时切入 **`333.3 MHz @ 750 mV`**（动态功耗较 500 MHz 降约 41%），静止 1.8 s 或息屏立即回落 `200 MHz @ 650 mV` 零待机损耗（支持 `/data/no_uiboost` 一键关闭）
   - 禁用内嵌 `rcS` 中的小米遥测守护进程 `onetrack &`（`--disable-onetrack`，已纳入 `--all`）
   - **可选进阶项**：`--disable-modem`（关闭 eSIM/ofono/xril 蜂窝栈改跑轻量 `miniap` 省电）；`--enable-boot-hook`（在 `rcS` 末尾植入一次性常驻引导钩子，开机执行 `/data/quickapp/files/com.hrv.o65m/boot.sh &`）；`--enable-canopus`（在 `xr_mpu_init @ 0x60f5e2d4` 精确修改 2 字节以清除 Region 1 的 `XN+PXN` 位，冷启动与深睡唤醒后均保持 `0x63xxxxxx` 模块可执行，无需 `pmconfig stay normal`）
2. **预装快应用精简与自定义 RPK 预埋（[scripts/patch_quickapp_romfs.py](scripts/patch_quickapp_romfs.py)）**  
   - 零外部依赖的纯 Python `genromfs -a 512` 解包/重打包与全量校验工具，支持直接处理 `vela_quickapp.bin` 或完整 OTA `.zip`。
   - 自动清理原版 `/quickapp` 中未登记在 `rpk_info.json` 内的 3 个冗余旧版 `.rpk`（约 2.03 MB），支持 `--debloat`（默认精简 17 个轻应用/小游戏，节省约 **6.49 MB**）、`--debloat-aggressive`（节省约 **8.82 MB** 并自动清理无用的 `framework-patches/wchat_65/`）、`--inject <app.rpk>` 预埋自制快应用、`--inject-ui-boost debug_bridge/ui_boost.wasm` 内置离线动态 333.3 MHz 加速守护，以及 `--inject-canopus-*` 直接把 Canopus 运行时与启动脚本预埋进 `/quickapp/` ROMFS 实现免手动安装。
3. **无调试口下的 WAMR 原生调试与动态加载桥（[debug_bridge/](debug_bridge/)）**  
   - 经逆向与实机验证本设备无 WLAN 硬件/驱动且 `adbd` 仅编译 USB 通道；联网依赖蓝牙隧道 `bt-net`（实机 `10.1.10.2 -> 10.1.10.1`）或 eSIM。
   - 基于固件内置 `iwasm`（支持 `--interp` 与 `thumbv8m.main` AOT v3，导出 **691 个原生 C/POSIX/Socket/`posix_spawn`/`insmod`/`dlopen`/`dlsymtab` 符号**），提供主动出站反向 TCP 调试代理源码及预编译模块（[debug_agent.c](debug_bridge/debug_agent.c) / [debug_agent.wasm](debug_bridge/debug_agent.wasm)，5.6 KB，已修复 NuttX `open`/`O_TRUNC`/`posix_spawn`/Vela 文件覆盖截断等全部 ABI 坑）、零依赖宿主机下发+调试控制台（[debug_server.py](debug_bridge/debug_server.py)）与带防重启死循环自毁保护的引导模板（[boot.sh.example](debug_bridge/boot.sh.example)）。
   - 配合 HRV 快应用 `v0.6.6` 导出页新增的 **「安装调试桥」** 一键按钮，免手动拷贝即可通过蓝牙共享网络无线下发 `boot.sh`、`debug_target.txt` 与 `debug_agent.wasm` 并查看 `boot.log`。
4. **「活力骑行」快捷键表盘（[scripts/patch_watchface_cycling_hr.py](scripts/patch_watchface_cycling_hr.py)）**  
   - 提取官方「活力跃动」表盘，为全部 6 套配色主题生成自定义公路自行车图标，并在全部 4 个控件槽位插入「骑行广播（`0x11870001`）」跳转，表盘一键直达心率广播。
5. **原生 WAMR HRV 后台引擎 + 零后台薄 UI 快应用（[debug_bridge/hrv_daemon.c](debug_bridge/hrv_daemon.c)、[hrv_quickapp/](hrv_quickapp/)）**  
   - **原生守护进程**（[hrv_daemon.wasm](debug_bridge/hrv_daemon.wasm)）：直接读取 `sensor_ppgd1` + `sensor_ppgd2`（`25 Hz` 相干相位对齐融合 `ch:12`）与 `sensor_accel0`（`MOTION_STD_THRESH=0.45` 体动门控），支持睡眠自适应调度（清醒 15 min / 睡着 5 min）与 `/data/no_hrv` 开关，完全脱离 QuickApp JS 生命周期独立待机。
   - **薄 UI 快应用 `v1.0.0`**（[hrv_quickapp/](hrv_quickapp/)）：零后台 JS 常驻，通过 `hrv_live.json`、`hrv_history.jsonl` 与 `hrv_cmd.txt` 与原生守护进程通信，提供实时看板、手动触发、历史回顾与局域网导出（经手机蓝牙网络共享转发至局域网接收端）；`hrv_dsp.js` / `sleep_scheduler.js` 同时保留独立 `node --test` 验证。
6. **零依赖本地 / Docker HRV 趋势看板（[scripts/hrv_dashboard.py](scripts/hrv_dashboard.py)、[dashboard/index.html](dashboard/index.html)、[deploy/hrv-server/](deploy/hrv-server/)）**  
   - 自动合并 `exports/` 下所有历史 CSV/Raw JSON，计算个人 `lnRMSSD` SWC 稳态正常带、恢复准备度评分（`0–100`）、整夜修复斜率、24 小时昼夜节律及骑行/训练建议；支持展开逐搏 **RR 折线图、Poincaré 散点图与 12s 去基线 PPG 脉搏波**。
7. **硬件 H.264/AAC 视频播放器 Canopus 模块（[canopus/modules/video-player-o65m/](canopus/modules/video-player-o65m/)、[analysis/VIDEO-PLAYER-O65M.md](analysis/VIDEO-PLAYER-O65M.md)）**  
   - 基于固件原生 `lvx_video_*`、Hantro x170 VPU（`/dev/hx170dec`）、VG-Lite GPU 与 `/dev/audio/pcm0p` 打通全屏硬解音画同步播放（`video_player` `v1.0.7`，预编译包 [canopus/video_player-1.0.7.canopus](canopus/video_player-1.0.7.canopus)），通过运行时 MPU `R1/R7/R8/R15` 无损切片动态提供 3–5 MB VPU Non-Cacheable 堆，根治退出爆音、`mediad` `pp_wait_consumed` 单线程自死锁及控制中心静音卡死，并内置 `bt-net` 非阻塞 HTTP/1.0 拉片客户端与伴生服务端 [serve_video.py](canopus/modules/video-player-o65m/serve_video.py)。
8. **轻量原生滚动条 Canopus 模块（[canopus/modules/scrollbar-o65m/](canopus/modules/scrollbar-o65m/)）与 WAMR 多实例 eSIM 修复**
   - `scrollbar` `v1.0.2` 通过纯运行时 `lv_timer` 扫描 `xwin`/`xlist`/`pageview` 按需开启系统原生滚动条（支持 `AUTO`/`ON` 切换与 `/data/scrollbar_enhancer.cfg` 持久化，无需固件补丁）；AP 补丁新增 WAMR（`iwasm`）多实例安全修复，保护 `/etc/ofonod.aot` 与 eSIM 通话/数据稳定运行。

---

## 二、GitHub Actions 自动构建与下载产物

每次推送 `main` 或打 `v*` 标签，[`.github/workflows/build-release.yml`](.github/workflows/build-release.yml) 会自动完成以下 5 个任务：
- `build-firmware`：运行 Python 单元测试并下载原版 `3.110.078.zip`，生成：
  - `3.110.078_o65m_hrv_mod.zip`（AP-only 魔改固件）
  - `vital_flow_cycling_hr_120917345996.bin`（活力骑行表盘）
  - `cpc_boot_init.wasm`（Canopus 无弹窗静默开机注册 WAMR 工具，CI 内 `clang --target=wasm32` 编译）
- `build-rpk`：运行 `npm test` 并打包签名生成 `com.hrv.o65m.release.*.rpk`
- `build-debloat-firmware`：对 AP 魔改固件与 Boot-Hook 调试版固件分别执行 `/quickapp` 精简并预埋刚构建好的 HRV 快应用及离线 `333.3 MHz` UI Boost 守护（`ui_boost.wasm`），生成：
  - `3.110.078_o65m_hrv_debloat_mod.zip`（AP 魔改 + 预装快应用精简 + 预埋 HRV 快应用 + **离线动态 333.3 MHz UI Boost**）
  - `3.110.078_o65m_hrv_debloat_debug_mod.zip`（同上 + `--enable-boot-hook` 常驻引导钩子，用于启动 WAMR 反向 TCP 调试终端）
  - `3.110.078_o65m_hrv_debloat_canopus_mod.zip`（同上 + `--enable-canopus` 清除 MPU Region 1 `XN+PXN` + 在 `/quickapp/` 预埋 `canopus_supervisor.elf`、`manager_icon.bin` 与 `cpc_boot_init.wasm`，刷机后免手动安装直接开机自启，支持 `/data/no_canopus` 与 `/data/canopus/` 覆盖）
- `build-docker`：多架构构建并推送 `ghcr.io/xxvinciaxx/redmiwatch5-hrv-server:latest`（`linux/amd64` + `linux/arm64`）
- `publish-release`：在 `v*` 标签或勾选发布的手动构建时，自动发布上述全部固件/表盘/RPK 产物以及 `hrv_daemon.wasm`、`ui_boost.wasm`、`canopus_supervisor.elf`、`manager_icon.bin`、`cpc_boot_init.wasm`、`boot.sh.example` 和 `SHA256SUMS.txt`。

---

## 三、快速部署与本地构建

### 1. Docker 一键启动接收端（`:8765`）与 HRV 趋势看板（`:8766`）

```bash
mkdir -p hrv-server/exports && cd hrv-server
curl -fsSLO https://raw.githubusercontent.com/xxvinciaxx/RedmiWatch5-ReserchNote/main/deploy/hrv-server/docker-compose.yml
docker compose up -d
```

- 浏览器打开 `http://<服务器IP>:8766` 查看 HRV 趋势看板；
- 手表端「HRV监测 → 历史 → 导出」填入该服务器局域网 IP（端口 `8765`）即可一键增量推送。

> 若部署在 macOS / Windows Docker Desktop，请在 `docker-compose.yml` 中注释 `network_mode: host` 并启用 `ports: ["8765:8765", "8766:8766"]`。

### 2. 本地源码手动构建固件与测试

```bash
# 1. 生成 AP-only 魔改固件（如需常驻引导钩子 / Canopus 深睡持久化可追加 --enable-boot-hook --enable-canopus）
python3 scripts/patch_o65m_3110078.py /path/to/3.110.078.zip --all -o 3.110.078_o65m_hrv_mod.zip

# 2. 精简 /quickapp 并预埋自定义 .rpk 与离线 UI Boost (333.3 MHz)
python3 scripts/patch_quickapp_romfs.py 3.110.078_o65m_hrv_mod.zip \
  --debloat --inject com.hrv.o65m.release.*.rpk \
  --inject-ui-boost debug_bridge/ui_boost.wasm \
  -o 3.110.078_o65m_hrv_debloat_mod.zip

# 3. 生成活力骑行快捷键表盘
python3 scripts/patch_watchface_cycling_hr.py --from-firmware /path/to/3.110.078.zip --new-id 120917345996 -o vital_flow_cycling_hr_120917345996.bin

# 4. 运行单元测试
python3 -m unittest discover -s scripts -p "test_patch_quickapp_romfs.py" -v
python3 -m unittest discover -s scripts -p "test_canopus_mpu_patch.py" -v
cd hrv_quickapp && npm test

# 5. 启动宿主机 HTTP 一键下发（:9998）+ 反向 TCP 调试控制台（:9999，默认 5s 心跳保活防 bt-net 断连）
python3 debug_bridge/debug_server.py --host 0.0.0.0 --port 9999 --stage-port 9998 --keepalive 5
#   接着在手表 HRV 快应用「导出 → 安装调试桥」填入电脑局域网 IP 一键写入并重启手表，即可经 bt-net 获得交互式 ap> 终端
```

---

## 四、仓库结构与逆向笔记索引

- [patch_rmw5.py](patch_rmw5.py)：原上游基础补丁脚本
- [canopus/](canopus/)：实机验证版 `canopus_supervisor.elf`、`manager_icon.bin`（供固件 `/quickapp/` ROMFS 免手动预埋使用），以及可选原生模块源码与模板（[cpu-freq-o65m](canopus/modules/cpu-freq-o65m/)、[video-player-o65m](canopus/modules/video-player-o65m/)、[scrollbar-o65m](canopus/modules/scrollbar-o65m/)、[rust-o65m 模板](canopus/templates/rust-o65m/)）
- [docs/CANOPUS_O65M_MODULE_DEV_GUIDE.md](docs/CANOPUS_O65M_MODULE_DEV_GUIDE.md) 与 [AGENTS.md](AGENTS.md)：面向人类开发者与 Coding Agent 的 `o65m` Canopus 模块开发规范（含 C / `#![no_std]` Rust 模板、符号表与 `CAN-P1-011` 避坑指南）
- [scripts/](scripts/)：`o65m 3.110.078` AP 补丁、`/quickapp` ROMFS 精简/预埋工具、表盘补丁、符号扫描与反汇编审计工具、接收端与看板后端
- [debug_bridge/](debug_bridge/)：基于内置 `iwasm`（WAMR）的反向 TCP 调试代理源码、Canopus CPC2 设备写入辅助（[cpc_send.c](debug_bridge/cpc_send.c)、[cpc_open_mgr.c](debug_bridge/cpc_open_mgr.c)、[cpc_boot_init.c](debug_bridge/cpc_boot_init.c)）、Python 宿主机控制台与防 Bootloop `boot.sh` 模板
- [analysis/](analysis/)：逆向分析文档与反汇编审计证据
  - [CANOPUS-O65M-BRINGUP.md](analysis/CANOPUS-O65M-BRINGUP.md)：**Canopus `o65m` (`3.110.078`)** 实机移植、MPU `XN/PXN`、`insmod ET_REL`、MIwear V8/V9 混合 ABI 与三连击 bug 修复全记录
  - [VIDEO-PLAYER-O65M.md](analysis/VIDEO-PLAYER-O65M.md)：**`o65m` H.264/AAC 硬解视频播放器**逆向与工程研究（`graph.conf` 管线、MPU Non-Cacheable 动态切片、`mediad` `pp_wait_consumed` + `devsink@display flush eos` 自死锁根因与修复、`media_proxy_once` 空指针 Pitfall）
  - [QUICKAPP-ROMFS-DEBLOAT.md](analysis/QUICKAPP-ROMFS-DEBLOAT.md)：`/quickapp` 分区结构、冗余包清理、RPK 预埋与 `onetrack` 遥测禁用
  - [NATIVE-DEBUG-AND-WAMR.md](analysis/NATIVE-DEBUG-AND-WAMR.md)：117 个 builtin 清单、`adbd` USB-only 证明、蓝牙 `bt-net`/SPP 调试与 WAMR 691 原生符号 ABI
  - [CURRENT-FIRMWARE-SENSOR-ACCESS.md](analysis/CURRENT-FIRMWARE-SENSOR-ACCESS.md)
  - [HEALTH-SENSOR-INTERFACES.md](analysis/HEALTH-SENSOR-INTERFACES.md)
  - [QUICKAPP-BRIDGE.md](analysis/QUICKAPP-BRIDGE.md)
  - [QUICKAPP-CAPTURE-STARTUP.md](analysis/QUICKAPP-CAPTURE-STARTUP.md)
  - [CAPTURE-NORMAL-MODE.md](analysis/CAPTURE-NORMAL-MODE.md)
  - [AP-PATCH-ACCEPTANCE-RECOVERY.md](analysis/AP-PATCH-ACCEPTANCE-RECOVERY.md)
  - [LOADING-OPTIONS.md](analysis/LOADING-OPTIONS.md)
- [hrv_quickapp/](hrv_quickapp/)：HRV 监测快应用源码与 `node --test` 单测
- [dashboard/](dashboard/)：零依赖离线 HRV 趋势可视化单页应用
- [deploy/hrv-server/](deploy/hrv-server/)：多架构 Docker 容器化打包与 Compose 配置
