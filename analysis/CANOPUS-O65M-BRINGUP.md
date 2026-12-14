# Canopus `o65m`（REDMI Watch 5 eSIM `3.110.078`）实机移植与 Bring-up 记录

> 完整 Canopus 移植代码、目标包与修复分支已推送至：[xxvinciaxx/Canopus (`feat/o65m`)](https://github.com/xxvinciaxx/Canopus/tree/feat/o65m)（commit `af13069d`）。

本文记录 **Canopus Supervisor + Native Manager UI + `ui_demo`** 在物理设备 **REDMI Watch 5 eSIM (`miwear.watch.o65m`，固件 `3.110.078`，XRING T1 / Cortex-M55)** 上从零跑通并通过交互验证的完整过程、踩坑细节与根因修复。

---

## 一、核心硬件与原厂 ABI 发现

### 1. MPU Region 1 `XN + PXN` 与深睡唤醒重置

- 芯片内核为 ARMv8.1-M Cortex-M55（`CPUID = 0x411fd221`）。
- 反汇编 `vela_ap.bin` 中 `xr_mpu_init @ 0x60f5e2d4` 及实机寄存器回读确认：
  - **Region 0**：`0x605C0000..0x61A5F8BF`，RO + EXEC（仅覆盖固件本体 `.text/.rodata`）。
  - **Region 1**：`0x61A5F8C0..0x63D73FFF`（覆盖 `.data/.bss` 与 `kmm_memalign` 主堆），原厂配置为：
    - `MPU_RBAR = 0x61a5f8c3`（bit 0 `XN = 1`）
    - `MPU_RLAR = 0x63d73ff9`（bit 4 `PXN = 1`，ARMv8.1-M 特权不可执行）
  - `insmod` 通过 `kmm_memalign` 将 `.ko`/Supervisor 分配在 `0x63xxxxxx`（落入 Region 1），仅清 `RBAR` 的 `XN` 位仍会因 `PXN=1` 触发 `CFSR = 0x00000101`（`IACCVIOL` + `IBUSERR`）。
- 此外，系统每次退出深睡会经 `0x60ffa00c` 重新调用 `xr_mpu_init` 覆写 Region 1 权限。
- **实机动态验证指令序列**（免刷机、重启自动失效还原）：

```bash
pmconfig stay normal
mw 0xe000ed98=1
mw 0xe000ed9c=0x61a5f8c2
mw 0xe000eda0=0x63d73fe9
insmod /data/canopus/supervisor.elf canopus_supervisor
```

> 后续持久化方向：`xr_mpu_init` 的 Region 3..15 权限表（`0x61a7e480`）位于可写 RAM 中且深睡保持，可进一步研究将可执行负载迁入或调整表项以摆脱 `pmconfig stay normal` 唤醒锁。

### 2. 原厂 NuttX `insmod` 对 `ET_REL` 只跳 `e_entry`

- 反汇编 `insmod @ 0x605c36a8` 发现：当 `e_type == 1`（`ET_REL`）时，`insmod` 直接跳转至 `textalloc + ehdr.e_entry`，**不会遍历 `.init_array`**（仅 `ET_DYN` 分支会执行 `.init_array`）。
- 解决方案：在 `manager/service/canopus_supervisor_module.c` 提供 `o65m` 专用的 `module_initialize()` 入口，并在 `scripts/build_canopus_supervisor.sh` 链接 `supervisor.elf`（`128,748 B`）后回填 ELF 头的 `e_entry = st_value(module_initialize) | 1`（置位 Thumb 位）。

### 3. `/bin/sh` 4 KB 栈限制与 `/dev/canopus` 设备节点坑

- **Shell 栈溢出**：`o65m` 的 `/bin/sh` 线程仅分配 `4,056 B` 栈空间，直接执行 `cat req.bin > /dev/canopus` 会触发栈溢出或异常。改为通过内置 WAMR（`iwasm --interp --heap-size=16384`，拥有 `65,400 B` 栈）运行 [debug_bridge/cpc_send.c](../debug_bridge/cpc_send.c) 与 [debug_bridge/cpc_open_mgr.c](../debug_bridge/cpc_open_mgr.c) 下发 CPC2 帧。
- **`cat /dev/canopus` 死循环坑**：一旦 `sup->last_kind == 1`，`canopus_supervisor_device_read` 不会向文件读取器返回 EOF，`cat /dev/canopus` 会持续阻塞循环从而卡死调试代理。**禁止运行 `cat /dev/canopus`**；仅在发起请求时用脚本单次 `write()` 后紧跟一次 `read()` 读取回包。
- **Manager 注册命令字**：向 `/dev/canopus` 注册原生 Manager 页面需发送 **`CANOPUS_CMD_NATIVE_STAGE`**（`cmd = 13 / 0x0d`，4 字节负载 `stage = 0`），而非 `CANOPUS_CMD_INSTALL`（`cmd = 2`，会返回 `7 / DISALLOWED`）。

---

## 二、MIwear V8/V9 混合 ABI 与崩溃现场定位修复

### 1. 混合结构体布局 & UI 主线程投递

- 通过反汇编 `vela_ap.bin`（`0x60EA3870..0x60EA49A6`）确认 `o65m 3.110.078` 处于 **V8/V9 混合过渡架构**：
  - 复用了 V8 的 **64 字节 `firmware_app_descriptor`**（`package_name` 位于 `+8u`）与 **88 字节通知记录**；
  - 同时采用了 V9（Band 10 Pro / Band 11 同代）的 **Page 回调偏移**：`+0x5c on_pause`、`+0x60 on_stop`、`+0x64 on_ui_destroy`（以及 `sizeof(canopus_target_page) == 116`）。
  - 在 `targets/_families/redmi-watch-5-esim.toml` 与 [scripts/recover_o65m_symbols.py](../scripts/recover_o65m_symbols.py) 中启用 `-DCANOPUS_MGR_V9_PAGE_CALLBACKS=1` 并在 `canopus_manager_target.c` 中精确隔离 V8 记录布局与 V9 Page 回调守卫。
- **UI 线程投递与息屏挂起问题**：`l2_tick`（基于 `lv_timer_create`）在息屏时会被 `miwear-refresh` 暂停。针对 `CANOPUS_SUP_ET_REL_ENTRY` 构建，在 `canopus_supervisor_l2.c` / `canopus_supervisor_platform.c` 中通过常驻 `miwear` libuv 循环驱动的 `l2_owner_tick`（`10 ms` 周期）延迟执行 `canopus_manager_native_install()` 与 `canopus_manager_native_open()`，保证安全在 UI owner 线程拉起原生页面。

### 2. 实机崩溃转储（`/data/log/crash.txt`）修正的两个符号地址

| 符号宏 | 原静态误判地址 | 崩溃表现 | 实机反汇编修正地址 | 验证依据 |
|---|---|---|---|---|
| `FW_APP_LOOKUP` | `0x60F031A9` | 亮屏唤醒崩溃，`BFAR: 000000ca`（`PC=0x60ea2d68`, `LR=0x60f031bf`） | **`0x60F02C49`**（入口 `0x60F02C48`） | `0x60F031A9` 实为 `app_lookup_by_pkg(const char *)`；经虚表 `0x618fb970[+4]` 定位真正的 `app_lookup(uint16_t)` |
| `FW_LVX_LIST_ITEM_UPDATE` / `FW_LVX_LIST_ROW_UPDATE` | `0x60B3BE9D` | 创建列表页崩溃，`BFAR: 00000032`（`PC=0x609b1984`, `LR=0x60b3c03d`） | **`0x60B3C0BD`**（入口 `0x60B3C0BC`） | `0x60B3BE9D` 为 5 参内部辅助函数，传入 `r1 == NULL` 必崩；`0x60B3C0BC` 为 6 参正式更新接口（含懒加载副标签） |

---

## 三、`ui_demo` 单击触发 3 次 Bug 根因与修复

在 `ui_demo` 成功渲染并在表盘/页面间正常返回后，实机复现了一个稳定现象：**每次点击计数器固定 `+3`**。结合实机探测与 `vela_ap.bin` 反汇编定位出双重根因：

1. **`host_hit_add` 槽位重复登记**（`manager/target/canopus_ui_host.c`）：
   原单循环同时检查 `hit_extra[i] == object` 与 `hit_extra[i] == NULL`，当同一控件先写入较高槽位（如 `hit_extra[2]` 为 `trailing`）后，再次调用会把同一指针重复写入低位的空槽（`hit_extra[0]`）。
   - 修复：拆分为两趟扫描（第一趟全表查重，未命中再进入第二趟找空槽写入）。
2. **`o65m` 原厂 `lvx_list_item_event @ 0x60b3b94c` 内部转发**：
   反汇编确认 `o65m` 的 `lvx_list_item_event` 会主动将输入事件 `1..8`（`PRESSED..CLICKED..RELEASED`）从 list item 转发给 `item->trailing`（偏移 `+112`），导致 `trailing` 槽位 #1 + #2 + item 主回调共触发 3 次（每次点击 `+3`）。
   - 修复：为 `redmi-watch-5-esim-3.110.078` 定义 `FW_LVX_LIST_ITEM_FORWARDS_TRAILING=1u`（已同步写入 `native_config.rs` 与 `generated/canopus_band11_addresses.h`），跳过列表行多余的 `trailing` 重复绑定，并在 `host_dispatch_row` 加入 `current != NULL && current != target` 冒泡保护。

---

## 四、实机端到端验证结果

1. Supervisor 编译校验：`canopus_supervisor-redmi-watch-5-esim-3.110.078.bin`（`128,748 B`，`summary: PASS`，`0 undefined`，`2046 relocs`）。
2. 模块加载与蓝牙链路：`insmod` 加载成功，**AstroBox** 经蓝牙 `L2 0x43` 正常识别 Supervisor 并读取模块列表。
3. 模块全流程：通过 WAMR `cpc_send.wasm` / `cpc_open_mgr.wasm` 完成 `ui_demo` 安装（`ui_demo.ko` / `ui_demo.cmi` 晋升）、启用、激活，并通过 `CANOPUS_CMD_NATIVE_STAGE` + `OPEN_MGR` 拉起原生 Canopus Manager。
4. 实机交互：Canopus 管理器入口、`ui_demo` 页面渲染、按钮点击计数每次严格 **`+1`**、Toggle 开关、详情子页跳转与返回表盘全部正常无 panic。

---

## 五、冷启动自动加载与持久化集成踩坑（实机验证）

1. **NuttX NSH `if` 嵌套深度限制（`CONFIG_NSH_NESTDEPTH = 3`）**：
   - 在实机测试 `/data/quickapp/files/com.hrv.o65m/boot.sh` 时，第 4 段原本使用 4 层嵌套 `if`，NuttX NSH 直接报错 **`nsh: if: nesting too deep`** 并中止整段（`.loading` 也不会写入），而前 3 段（2 层嵌套）可正常执行。
   - **解法**：使用 `/tmp/.canopus_go` 等状态标记将脚本中的 `if` 嵌套拍平到 **`<= 2` 层**，即可稳定在冷启动后执行 `insmod` 与 `cpc_boot_init.wasm`。
2. **`/data/app/system/uninstall_app.db` 导致图标被系统自动收回**：
   - 实机验证中发现 `cpc_boot_init.wasm` 5 步全部返回 `result=5`、`"Canopus 已加载，管理器可用。"` 通知也已弹出，但应用列表无图标且回收表 `list1` 计数每次 `+1`。
   - 反汇编 `vela_ap.bin` 中事件 `27` 监听函数 **`install_app_cb @ 0x60adcdc0`** 确认：若包名曾被用户卸载删除并写入 `/data/app/system/uninstall_app.db`（内存链表 `0x61a72450`），系统会在 `app_install` 广播后毫秒级自动调用 `app_launcher_del @ 0x609f336c` 与 `packagemanager_app_unregister @ 0x60f03335` 删图标并移入 `list1`。
   - **解法**：备份后清理 `/data/app/system/uninstall_app.db` 并从内存 `uninstall_list` 摘除 `com.canopus.manager`，实机重跑 `cpc_boot_init.wasm` 后图标立刻恢复且重启后持续保留。
3. **免手动安装固件集成（`3.110.078_o65m_hrv_debloat_canopus_mod.zip`）**：
   - 通过 [patch_quickapp_romfs.py](../scripts/patch_quickapp_romfs.py) 的 `--inject-canopus-supervisor`、`--inject-canopus-icon`、`--inject-canopus-init` 参数，将 [canopus/canopus_supervisor.elf](../canopus/canopus_supervisor.elf)、[canopus/manager_icon.bin](../canopus/manager_icon.bin) 与 CI 编译的 `cpc_boot_init.wasm` 直接预埋入 `/quickapp/` ROMFS。
   - 开机后由 `/quickapp/u.sh` 自动将 `manager_icon.bin` 释放到 `/data/canopus/`（若不存在），并按 **用户 `/data/canopus/` 覆盖优先、ROMFS `/quickapp/` 保底** 的顺序完成 `insmod` 与静默注册，日志写入 `/data/canopus/boot.log`（保留 `/data/no_canopus` 一键关闭开关、`~/.loading` 防重启循环锁及 `/tmp/.canopus_started` 防与 `boot.sh` 重复加载标记）。
