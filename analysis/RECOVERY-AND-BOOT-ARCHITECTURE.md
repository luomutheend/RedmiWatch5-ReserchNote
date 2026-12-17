# REDMI Watch 5 eSIM (`o65m`) 启动链、分区结构与 Recovery 失效原因分析

> **适用目标**：REDMI Watch 5 eSIM（`miwear.watch.o65m`，固件 `3.110.078`）  
> **证据来源**：本文全部结论均基于本仓库已提取的 SBL / OTA / 工厂槽真实启动脚本（[boot-evidence/vela_sbl/](boot-evidence/vela_sbl/)、[boot-evidence/vela_ota/](boot-evidence/vela_ota/)、[boot-evidence/vela_ap_f/](boot-evidence/vela_ap_f/)）与静态反汇编审计（[AP-PATCH-ACCEPTANCE-RECOVERY.md](AP-PATCH-ACCEPTANCE-RECOVERY.md)）。

---

## 一、核心结论

社区中常有说法称“`o65m` 是类似安卓的 A/B 分区且带有 Recovery，反编译后发现 Recovery 失效了”。结合 `3.110.078` 实际启动脚本核查，真实情况如下：

1. **`o65m` 并不是安卓式的「A/B 正常系统双槽 + 独立按键 Recovery 菜单」**。它的双槽实际上是 **正常用户槽（`ap` / `tee`）** 与 **产线工厂槽（`ap_f` / `tee_f`）**，而非两个可无感回滚的正常系统槽。
2. **没有常驻独立 Recovery 分区**。所谓的 “Rec” 其实是 SBL 里的 [ota_recovery.sh](boot-evidence/vela_sbl/sh/ota_recovery.sh)，它仅在 `/data/ota/ota.zip` 存在时临时挂载并加载包内的 `vela_ota.bin` 执行刷机，没有任何实体按键能呼出交互式恢复菜单。
3. **为什么表现上“失效/不可用”**：一方面 `ota_recovery.sh` 对 `vela_ota.bin` 执行严格 `xr_avb_verify` 验签（失败直接 `exit`）且重试 4 次自动删除 `ota.zip`；另一方面 SBL 的 `fastbootd`/YMODEM 与工厂槽 `adbd` 均依赖物理 USB/UART，而零售版手表未引出外露数据口。
4. **能否修复**：在不修改受前级验签保护的 `vela_sbl` 的前提下，**无法将其“修复”为安卓式按键救砖 Recovery**；强行修改 `vela_sbl` 存在直接硬砖风险。务实的工程边界是严格不碰 `vela_sbl` / `ap_f`，把高风险能力放在用户态并配防 Bootloop 自毁保护。

---

## 二、真实启动链路与三套路径

根据 [vela_sbl/init.d/rcS](boot-evidence/vela_sbl/init.d/rcS)，SBL 启动后按顺序依次经过：

1. **`sh /etc/sh/fast_boot.sh`（Fastboot + YMODEM 路径）**  
   来源：[boot-evidence/vela_sbl/sh/fast_boot.sh](boot-evidence/vela_sbl/sh/fast_boot.sh)
   - 当 `resetcause == cpu_soft_reset(bootloader)` 或 `/data/fastboot` 存在时，拉起 `fastbootd` 与串口 YMODEM 接收器 `rb -k 32 -f /dev --skip_prefix vela_ --skip_suffix .bin`。
   - **限制**：零售版手表充电触点仅供电、无 USB D+/D- 与外露串口，不拆机飞主板测试点无法接入宿主机。

2. **`sh /etc/sh/ota_recovery.sh`（临时 OTA 刷机路径，即常说的 “Rec”）**  
   来源：[boot-evidence/vela_sbl/sh/ota_recovery.sh](boot-evidence/vela_sbl/sh/ota_recovery.sh) 与 [boot-evidence/vela_ota/init.d/rcS](boot-evidence/vela_ota/init.d/rcS)
   - 检查 `/data/ota/ota.zip` 是否存在；不存在则直接 `exit` 进入正常启动。
   - 若存在：检查电量 → 累计 `/data/sbl_ota_sh_times` 重试计数 → `mount -t zipfs -o /data/ota/ota.zip /ota` → `xr_load_image -n /ota/vela_ota.bin` → `xr_avb_verify ota/vela_ota.bin etc/ssl/curl/key.avb` → `boot /ota/vela_ota.bin`。
   - 进入 `vela_ota.bin` 后，由 [vela_ota/init.d/rcS](boot-evidence/vela_ota/init.d/rcS) 启动 `miwear_recovery_ota`、执行 `zip_verify` 与包内 `ota.sh` 完成分区刷写与蓝牙固件升级。

3. **`xr_bl` + `sh /etc/sh/start_boot.sh`（用户槽 vs 工厂槽引导）**  
   来源：[boot-evidence/vela_sbl/sh/start_boot.sh](boot-evidence/vela_sbl/sh/start_boot.sh) 与 [boot-evidence/vela_ap_f/init.d/rcS](boot-evidence/vela_ap_f/init.d/rcS)
   - 读取持久化标志 `bootflag read resetcause_flag`：
     - `user`（默认）：加载 `/dev/tee` 与 `/dev/ap` 并启动正常手表系统；
     - `factory`（`resetcause_flag == 0`）：加载 `/dev/tee_f` 与 `/dev/ap_f`，启动产线工厂系统（运行 `adbd`、`factory`、`BTCONN`，无正常表盘与用户恢复 UI）。
   - `xr_bl` 中存在异常重启计数超过 5 次后将 `resetcause_flag` 置为 `0` 回退至工厂槽的逻辑，但该路径回退的是产线工厂系统，且未经过零售机救砖验证。

| 路径 | 入口位置 | 触发条件 | 为什么不能当成安卓式救砖 Rec |
| :--- | :--- | :--- | :--- |
| `ota_recovery.sh` + `vela_ota.bin` | `vela_sbl` | `/data/ota/ota.zip` 存在 | 非独立常驻分区；无按键菜单；`xr_avb_verify` 失败直接 `exit`；重试 4 次自动删包 |
| `ap_f` / `tee_f` 工厂槽 | `start_boot.sh` | `resetcause_flag == 0`（如异常重启 > 5 次） | 仅拉起产线 `adbd`/`factory`/`BTCONN`，无外露 USB 且无用户恢复界面 |
| `fast_boot.sh` | `vela_sbl` | `cpu_soft_reset(bootloader)` 或 `/data/fastboot` | 需物理 USB/UART 通讯，零售版无外露数据口 |
| `fbl_erasure` | `start_boot.sh` | `buttons_check` 或 `/ppt/force_dl_flag` | **危险**：执行启动存储擦除进入底层下载模式，不是安全恢复菜单，切勿盲试按键组合 |

---

## 三、为什么反编译后会认为「Rec 失效」？

1. **AVB 验签策略不对称**：
   - 在 [start_boot.sh](boot-evidence/vela_sbl/sh/start_boot.sh) 中，加载 `ap` / `tee` 时 `xr_avb_verify` 失败仅打印 `avb_verify ap fail!`，并未 `exit`，随后仍会执行 `boot /dev/tee`；
   - 但在 [ota_recovery.sh](boot-evidence/vela_sbl/sh/ota_recovery.sh) 中，`xr_avb_verify ota/vela_ota.bin etc/ssl/curl/key.avb` 失败后会**立即 `exit`** 跳过 OTA 退回普通启动，导致自制或修改过签名的 `ota.zip` 无法通过该路径启动。
2. **4 次失败自动清包**：
   - `ota_recovery.sh` 每次尝试都会向 `/data/sbl_ota_sh_times` 追加字符 `0`，累计到 `"0000"`（4 次）时自动删除 `/data/ota/ota.zip` 与临时目录，防止卡死在坏包里，但也意味着无法靠残留包反复尝试恢复。
3. **硬件物理口缺失**：
   - 无论是 `fast_boot.sh` 的 `fastbootd` / YMODEM 还是 `vela_ap_f` 的 `adbd`，在零售版未拆机的情况下都缺乏物理通信通道。
4. **误把 `fbl_erasure` 当成按键进 Rec**：
   - 脚本中虽然存在 `fbl_erasure buttons_check`，但其实际行为是擦除启动分区以进入底层下载模式，而非弹出恢复菜单。

---

## 四、能否修复？以及现实可行的安全策略

### 1. 为什么不建议“修复”成独立按键 Rec
控制启动分支的 `ota_recovery.sh`、`start_boot.sh`、`fast_boot.sh` 全部位于 `vela_sbl` 内，而 `vela_sbl` 由更底层的 Bootloader 加载并验签。一旦修改 `vela_sbl` 触发前级验签失败，设备会直接停在 SBL 之前变硬砖，且零售机无外露 USB/UART 口难以自行抢救。

### 2. 当前架构下真正可行的防变砖与回退实践
- **严格隔离底包边界**：所有魔改仅作用于 `vela_ap.bin`、`vela_quickapp.bin`、`vela_sensor.bin`，**绝不触碰 `vela_sbl` 与 `ap_f` / `tee_f`**。
- **高风险逻辑下沉至用户态并加防 Bootloop 自毁保护**：
  - Canopus 原生框架通过 `/data/canopus/.loading` 守护（开机加载崩溃一次，下次自动跳过加载）与 `/data/no_canopus` 一键停用开关保障安全；
  - `ui_boost` 与 `hrv_daemon` 分别具备 `/data/no_uiboost`、`/data/no_hrv` 紧急开关；
  - `boot.sh` 调试桥仅在 `/data/quickapp/files/com.hrv.o65m/debug_target.txt` 存在时启动。
- **系统仍可启动 / 调试桥可用时的官方回退方式**：
  - 将**未经修改的官方原版 `3.110.078.zip`**（可通过 `xr_avb_verify`）放置为 `/data/ota/ota.zip` 后重启，SBL 会经 `ota_recovery.sh` 自动引导官方 `vela_ota.bin` 完整恢复原厂固件。（注意：只要该文件存在，下次重启就会立刻触发重刷，不可长期存放在 `/data/ota/` 中；且该方式仅适用于系统仍能进入或能访问 `/data` 的场景，无法救治已经无法启动的硬砖。）
