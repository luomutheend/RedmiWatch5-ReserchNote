# canopus/modules/scrollbar-o65m (v1.0.2)

适用于 **REDMI Watch 5 eSIM (`o65m`, FW `3.110.078`)** 的零固件修改、轻量级 Canopus 原生滚动条增强模块。

## 原理

固件内绝大多数原生滚动页面和列表都基于 `xwin`（`0x618f91d0`）及其子类 `xlist`（`0x618f89f4`）、`pageview`（`0x618ff598`），控件本身已内置细条滚动条和自动淡出逻辑，但多处页面初始化时显式调用了 `xwin_set_scrollbar_mode(obj, 1)`（OFF）将其隐藏。

本模块不修改固件镜像、不注入 hook、不新建外部 LVGL 控件，仅通过 LVGL 主线程 `350ms` 轻量定时器扫描当前前台页面树，将符合条件的 `xwin` / `xlist` / `pageview` 容器模式从 `OFF (1)` 切回 `AUTO (2)`（或在设置中切为 `ON (0)`），默认排除 `xtileview`（`0x618f90a0`）与小尺寸子控件。

## 构建与安装

```bash
export CANOPUS_ROOT="$HOME/redmiwatch5esim/Canopus"
CANOPUS_BIN="$CANOPUS_ROOT/target/release/canopus"

"$CANOPUS_BIN" build --manifest canopus/modules/scrollbar-o65m/Canopus.toml
"$CANOPUS_BIN" package --manifest canopus/modules/scrollbar-o65m/Canopus.toml \
  --output scrollbar-1.0.2.canopus

canopus-push install scrollbar-1.0.2.canopus
```

## 手表端控制

在手表 **Canopus Manager** → **滚动条增强** 中可随时切换：
- **启用原生滚动条**：开启 / 关闭（关闭或停用模块即停止扫描并恢复系统默认行为）
- **常显模式**：默认关闭（`AUTO` 滚动时显示并自动淡出），开启后切换为 `ON` 常显
- **包含 Tileview**：默认关闭，避免横向分页容器误显竖向滚动条
- 配置自动持久化到 `/data/scrollbar_enhancer.cfg`
