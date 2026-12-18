# REDMI Watch 5 eSIM (`o65m`, FW `3.110.078`) — Vivante `VG-Lite` 2.5D 硬件矢量 GPU 接口逆向记录

本文档记录从原厂 `3.110.078` `vela_ap.bin`（加载基址 `0x605C0000`，XRING T1 ARM Cortex-M55）中直接提取并交叉验证的 **24 个 Vivante `VG-Lite` 硬件矢量 GPU 函数地址**、精确结构体内存布局，以及零刷机 Canopus 模块接入方法。

## 1. 已验证符号表（Thumb-2 地址 `addr | 1`）

以下地址均通过 LVGL v9 `lv_draw_vg_lite_*.c` 中 `LV_VG_LITE_CHECK_ERROR` 字面量池交叉引用及函数序言反汇编逐一确认（驱动源文件 `../xr_libs/gpu/drv/VGLite/vg_lite.c`）：

| 函数名 | Thumb-2 入口 | 类别 | 验证特征 / 调用点 |
|---|---|---|---|
| `vg_lite_set_scissor` | `0x60faa7e9` | 裁剪 | 2 处调用（`0x60a0842e`, `0x60a08498`） |
| `vg_lite_enable_scissor` | `0x60faa811` | 裁剪 | `0x60a083f8` |
| `vg_lite_set_CLUT` | `0x60faa835` | 调色板 | `0x60a07e2e` |
| `vg_lite_set_color_key` | `0x60faa871` | 色键 | `0x60a08618` |
| `vg_lite_identity` | `0x60faa8b1` | 矩阵 | 3 处调用 |
| `vg_lite_translate` | `0x60faa909` | 矩阵 | 10 处调用（Hard-Float `s0/s1`） |
| `vg_lite_scale` | `0x60faaa55` | 矩阵 | 5 处调用（Hard-Float `s0/s1`） |
| `vg_lite_rotate` | `0x60faab55` | 矩阵 | 2 处调用（`vdiv.f32 s18, s0, s14` 确认 Hard-Float） |
| `vg_lite_draw` | `0x60faade1` | 矢量绘制 | 8 处调用（硬件贝塞尔/抗锯齿填充） |
| `vg_lite_draw_pattern` | `0x60fab709` | 纹理填充 | 4 处调用 |
| `vg_lite_draw_grad` | `0x60fac8a1` | 渐变绘制 | `0x60a05a10` |
| `vg_lite_allocate` | `0x60fae939` | 显存分配 | `vg_lite_init_grad` (`0x60fb081a`) 调用，检查 `+0xb7` 与 `+0x0e` |
| `vg_lite_free` | `0x60faec45` | 显存释放 | `memcmp` 长度 `0xbc`，清零 `+0x10`/`+0x14` |
| `vg_lite_query_feature` | `0x60faf0a5` | 硬件查询 | 17 处调用（`cmp r0, #0x2d`） |
| `vg_lite_finish` | `0x60faf0c5` | 同步 | `0x60a08580`（阻塞等待 GPU 完成） |
| `vg_lite_clear` | `0x60faf7b9` | 清屏 | `0x609cbff4` |
| `vg_lite_blit_rect` | `0x60fafb25` | 硬件混合 | 2 处调用（`0x609cab9c`, `0x609caff2`） |
| `vg_lite_flush` | `0x60fb06f9` | 提交 | `0x60a0852a`（异步提交命令缓冲） |
| `vg_lite_init_grad` | `0x60fb07f5` | 渐变 | 写入 `+0xb4` `width=0x400, height=1`，调用 `vg_lite_allocate(grad+0xb4)` |
| `vg_lite_set_grad` | `0x60fb0825` | 渐变 | `subs r4, r1, #1; cmp r4, #0xf`（校验 `count` 1..16） |
| `vg_lite_update_grad` | `0x60fb0895` | 渐变 | `0x60a05760` |
| `vg_lite_clear_grad` | `0x60fb0a45` | 渐变 | `0x60a056a6` |
| `vg_lite_get_grad_matrix` | `0x60fb0ab5` | 渐变 | `adds r0, #0x84; bx lr` |
| `vg_lite_get_parameter` | `0x60fb0ac5` | 参数查询 | `0x60a084f6` |

## 2. 二进制实测结构体布局

通过反汇编 `vg_lite_init_grad`（`0x60fb07f4`）、`vg_lite_clear_grad`（`0x60fb0a44`）、`vg_lite_allocate`（`0x60fae938`）与 `vg_lite_free`（`0x60faec44`）精确确认：

- **`vg_lite_buffer_t`（总大小 `0xbc` = 188 字节）**：
  - `+0x00` `width` (`int32_t`)，`+0x04` `height` (`int32_t`)，`+0x08` `stride` (`int32_t`)
  - `+0x0e` `format` (`uint16_t`：`0x400` = `RGBA8888`，`0x401` = `BGRA8888`，与 LVGL v9 `LV_COLOR_FORMAT_ARGB8888 = 0x10` 内存字节序完全一致)
  - `+0x10` `handle` (`void *`)，`+0x14` `memory` (`void *`)，`+0x18` `address` (`uint32_t`)
  - `+0xb7` `mem_mode` (`uint8_t`：`0` = `VG_LITE_LINEAR`，`8` = `VG_LITE_TILED`)
- **`vg_lite_linear_gradient_t`（总大小 `0x170` = 368 字节）**：
  - `+0x00` `colors[16]`，`+0x40` `count`，`+0x44` `stops[16]`，`+0x84` `matrix`（36 B）
  - `+0xb4` `image`（188 B `vg_lite_buffer_t`）

## 3. Canopus 零刷机接入规范

1. **头文件**：直接引入 `canopus/templates/o65m_vg_lite.h`（或参考完整可安装示例 `canopus/modules/vglite-demo-o65m/`）。
2. **浮点 ABI**：仅 `vg_lite_translate/scale/rotate` 三个函数通过 `s0`/`s1` 传递 `float`；其余 21 个接口全为整数/指针参数（`r0..r3`），软硬浮点完全兼容。若 Canopus 构建链未启用 `-mfloat-abi=hard`，可使用头文件内置的纯 C `o65m_vg_mat_identity` / `o65m_vg_mat_set_trs` 直接写入 `vg_lite_matrix_t`。
3. **线程与显存安全**：所有 `vg_lite_*` 调用必须在 LVGL 主线程（如 `lv_timer` 回调或 Canopus UI 事件回调）内执行，避免与系统 UI 帧提交并发抢占 Vivante 命令队列；离屏画布优先用 `o65m_vg_lite_allocate()` 分配，确保满足 DMA 非缓存与 64 字节对齐要求。
