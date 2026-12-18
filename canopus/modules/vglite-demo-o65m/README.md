# `vglite-demo-o65m` — Vivante `VG-Lite` 2.5D 硬件矢量 GPU 实机验证模块

基于 `o65m` `3.110.078` 原厂 `vela_ap.bin` 内置 Vivante `VG-Lite` 驱动的零刷机 Canopus 测试模块（ABI v2）。

## 功能

在手表端 **Canopus Manager -> VG-Lite GPU 测试** 页面提供两项实机测试：

1. **一键硬件自检**：调用 `vg_lite_allocate` 分配 `128×128 BGRA8888` 显存，依次执行 `vg_lite_clear`、`vg_lite_init_grad` / `set_grad` / `update_grad`、`vg_lite_draw_grad`（抗锯齿三次贝塞尔星形渐变）、`vg_lite_draw`（实心矢量内核）与 `vg_lite_finish`，统计 GPU 实际光栅化写入的非背景像素数与错误码，最后完整 `vg_lite_clear_grad` / `vg_lite_free` 释放。
2. **实机全屏动画演示**：在 `lv_layer_top()` 创建居中 `240×240` `lv_image`（零拷贝直连 `vg_lite_buffer_t.memory`），通过 33 ms（~30 FPS）LVGL 定时器驱动硬件 GPU 实时渲染旋转抗锯齿渐变贝塞尔矢量图形；点击屏幕任意位置或停用模块即自动释放显存并退出。

## 构建与推送

```bash
# 在 Canopus 工具链目录下构建
canopus build canopus/modules/vglite-demo-o65m

# 推送至手表并激活
canopus-push <output.canopus>
```
