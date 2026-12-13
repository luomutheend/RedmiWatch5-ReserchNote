# REDMI Watch 5 eSIM (`o65m`) 逆向研究、魔改固件、HRV 监测快应用与本地/Docker 分析看板

> 基于 [sensen1234/RedmiWatch5-ReserchNote](https://github.com/sensen1234/RedmiWatch5-ReserchNote) 继续深入研究与扩展（Apache-2.0）。
> [!WARNING]
> 本项目仅针对 **REDMI Watch 5 eSIM (`miwear.watch.o65m`，固件 `3.110.078`)**。刷机存在风险，请先核对设备型号与固件版本并自行承担刷机风险。

---
## 注意v0.7.0以及以后版本都为开发版本固件 请勿刷入 目前只有v0.6.4经过实机测试不会变砖
## 一、核心成果总览

1. **魔改固件（[scripts/patch_o65m_3110078.py](scripts/patch_o65m_3110078.py)）**  
   仅对 `vela_ap.bin` 做字节校验常量/指令级精准补丁，不改动分区布局及其余 32 个包内文件：
   - 解除快应用与表盘 **20 个数量上限 → 256 个**，释放 **350 MB 空间保留 → 32 MB**
   - 原生 PPG 裸通路 `sensor_ppgd`（`0x61213018`）映射至 `subscribeHumidity()`，一次返回全部 24 B FIFO 样本并锁频 25/50 Hz
   - 后台快应用保活：禁用 `music_timeout_cb` 60s 强杀，息屏后持续维持 JS 定时器（支持夜间 5 分钟 / 清醒 15 分钟自动采样）
   - 保留 iOS Mi Fitness 配对同步后安装的自制快应用（禁止官方同步清理用户快应用）
   - 「心率广播」置顶到设置菜单首位且跳过二次确认弹窗；表盘「指南针」控件槽位（`0x18`）重定向至「心率广播」
   - LVGL 滑动/拖拽交互响应与惯性阻尼微调
2. **「活力骑行」快捷键表盘（[scripts/patch_watchface_cycling_hr.py](scripts/patch_watchface_cycling_hr.py)）**  
   - 提取官方「活力跃动」表盘，为全部 6 套配色主题生成自定义公路自行车图标，并在全部 4 个控件槽位插入「骑行广播（`0x11870001`）」跳转，表盘一键直达心率广播。
3. **HRV 监测快应用（[hrv_quickapp/](hrv_quickapp/)）**  
   - **DSP 算法**（[hrv_dsp.js](hrv_quickapp/src/common/hrv_dsp.js)）：`0.5–3.5 Hz` 双二阶 Butterworth 级联带通滤波、预热期三次方偏度极性锁定（彻底消除 60s 内极性反复翻转）、累计样本滑窗 PLL 去抖（修正拆包导致的采样率偏差）、严格不应期 + 二次谐波拦截 + 回溯中位数离群清洗。
   - **睡眠自适应调度**（[sleep_scheduler.js](hrv_quickapp/src/common/sleep_scheduler.js)）：每次自动采集先静默读取步数差值再启动 PPG；识别睡着后自动切为每 5 分钟采集 60s，清醒时每 15 分钟采集 60s。
   - **存储与导出**：支持保存 **400 条汇总 + 最近 200 条完整逐搏 PPG/RR**；提供局域网 Wi-Fi **增量导出**。
4. **零依赖本地 / Docker HRV 趋势看板（[scripts/hrv_dashboard.py](scripts/hrv_dashboard.py)、[dashboard/index.html](dashboard/index.html)、[deploy/hrv-server/](deploy/hrv-server/)）**  
   - 自动合并 `exports/` 下所有历史 CSV/Raw JSON（按 `timestamp_ms` 去重、过滤早期畸变基线）。
   - 计算个人 `lnRMSSD` SWC 稳态正常带、恢复准备度评分（`0–100`）、整夜前半段→后半段修复斜率、24 小时昼夜节律及中文骑行/训练建议。
   - 点击任意 `RAW` 记录可展开 **RR 间期折线图、Poincaré 庞加莱散点图（SD1 / SD2 / SD2:SD1）与 12s 去基线 PPG 脉搏波**。

---

## 二、GitHub Actions 自动构建与下载产物

每次推送 `main` 或打 `v*` 标签，[`.github/workflows/build-release.yml`](.github/workflows/build-release.yml) 会自动完成以下 4 个任务：
- `build-firmware`：下载原版 `3.110.078.zip`（默认取自本仓库 `stock-3.110.078` 预发布资产，亦可在手动触发时指定 URL），运行补丁脚本生成：
  - `3.110.078_o65m_hrv_mod.zip`（魔改固件）
  - `vital_flow_cycling_hr_120917345996.bin`（活力骑行表盘）
- `build-rpk`：运行 `npm test` 单元测试并通过 `aiot-toolkit` 打包签名生成：
  - `com.hrv.o65m.release.*.rpk`（HRV 监测快应用）
- `build-docker`：多架构构建并推送 Docker 镜像至 GitHub Container Registry（`linux/amd64` + `linux/arm64`）：
  - `ghcr.io/xxvinciaxx/redmiwatch5-hrv-server:latest`
- `publish-release`：在 `v*` 标签或勾选发布的手动构建时，自动生成包含上述所有产物及 `SHA256SUMS.txt` 的 **GitHub Release**。

---

## 三、快速部署

### 1. Docker 一键启动接收端（`:8765`）与 HRV 趋势看板（`:8766`）

```bash
mkdir -p hrv-server/exports && cd hrv-server
curl -fsSLO https://raw.githubusercontent.com/xxvinciaxx/RedmiWatch5-ReserchNote/main/deploy/hrv-server/docker-compose.yml
docker compose up -d
```

或直接使用仓库内 [deploy/hrv-server/docker-compose.yml](deploy/hrv-server/docker-compose.yml)：
- 浏览器打开 `http://<服务器IP>:8766` 查看 HRV 趋势看板；
- 手表端「HRV监测 → 历史 → 导出」填入该服务器局域网 IP（端口 `8765`）即可一键增量推送。

> 若部署在 macOS / Windows Docker Desktop，请在 `docker-compose.yml` 中注释 `network_mode: host` 并启用 `ports: ["8765:8765", "8766:8766"]`。

### 2. 本地源码手动运行

```bash
# 生成魔改固件与表盘
python3 scripts/patch_o65m_3110078.py /path/to/3.110.078.zip --all -o 3.110.078_o65m_hrv_mod.zip
python3 scripts/patch_watchface_cycling_hr.py --from-firmware /path/to/3.110.078.zip --new-id 120917345996 -o vital_flow_cycling_hr_120917345996.bin

# 运行快应用单元测试
cd hrv_quickapp && npm test

# 启动本地接收端 & 看板
TZ=Asia/Shanghai python3 scripts/hrv_export_server.py --port 8765
TZ=Asia/Shanghai python3 scripts/hrv_dashboard.py --host 0.0.0.0 --port 8766 --open
```

---

## 四、仓库结构与逆向笔记索引

- [patch_rmw5.py](patch_rmw5.py)：原上游基础补丁脚本
- [scripts/](scripts/)：`o65m 3.110.078` 固件/表盘补丁、符号扫描与反汇编审计工具、接收端与看板后端
- [analysis/](analysis/)：逆向分析文档与反汇编审计证据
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
