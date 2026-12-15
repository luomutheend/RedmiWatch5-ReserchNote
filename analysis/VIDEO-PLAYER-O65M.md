# `o65m`（REDMI Watch 5 eSIM `3.110.078`）H.264/AAC 硬解视频播放器逆向与工程研究

> 模块源码：[`canopus/modules/video-player-o65m/`](../canopus/modules/video-player-o65m/)  
> 预编译产物：[`canopus/video_player-1.0.7.canopus`](../canopus/video_player-1.0.7.canopus)（`33,280 B`，SHA-256：`57e56dce1a2af276b415287b59d063e558f55dc37621c66ba350c9ed7c379976`）  
> 符号清单：[`canopus/modules/video-player-o65m/symbols/`](../canopus/modules/video-player-o65m/symbols/)（15 份结构化 Thumb 符号 JSON）

本文记录在 **REDMI Watch 5 eSIM (`miwear.watch.o65m`)** 固件 **`3.110.078`**（`vela_ap.bin` 加载基址 `0x605C0000`，SHA-256 `5854008a0df5e2d2a04e0dc1187403bcbf56c7b0254d6c5d589cbb311457f400`）上打通 **Hantro x170 VPU 硬件视频解码 + VG-Lite 2D GPU 合成 + AAC 音频同步输出** 全链路，并解决运行时 VPU 非缓存内存切片、退出爆音、`Vtun_Video` 占用死锁以及控制中心「静音」卡死问题的完整逆向与验证结果。

---

## 一、原厂多媒体管线与硬件链路

反汇编 `vela_ap.bin` 内嵌 `/etc/media/graph.conf`（`0x612e7998`）及 `ext/video/lvx_video_adapter.c`，确认手表 AP 侧的视频播放由 **`mediad`（PID 104）** 统一调度：

```text
[MP4: H.264 + AAC]
   │
   ▼
movie_async@Video0[a1][v1]
   ├── [v1] ──► Hantro x170 VPU (/dev/hx170dec + /dev/memalloc ioctl 0x5e01..0x5e0f @ 0x60faa580)
   │               └──► devsink@display=format=vtun:server_path=Vtun_Video:pixel_fmt=23:frame_count=1
   │                       └──► miwear UI 线程 (lvx_video_frame_cb @ 0x60aae679 + VG-Lite GPU 缩放上屏)
   │
   └── [a1] ──► volume=precision=fixed,volume@VolMedia2=precision=fixed[media2]
                   └──► [media1][media2][sport]amix@mix2 ──► adevsink@NormalPlay=/dev/audio/pcm0p
```

关键特性：
- 屏幕分辨率 **`432 × 514`**，推荐视频帧尺寸 **`432 × 512`**（16 像素对齐，H.264 Main Profile L3.1 `yuv420p`，无 B 帧 `-bf 0`，AAC-LC `44.1 kHz` 单声道）。
- VPU 解码缓冲区与硬件帧存必须落在 **Non-Cacheable DMA 内存** 中；原厂 `/dev/memalloc` 通过全局 `ap_uncache` 堆指针（`*0x61be288c`）分配物理帧存。
- 应用侧通过 LVGL v9 的 **`lvx_video_*`** 控件与 `mediad` 交互：创建控件并 `lvx_video_set_src()` 后，由状态事件回调 `ev=1` 触发 `lvx_video_start()`，再经 `33 ms` 定时器驱动 `lvx_video_frame_cb(fake_ev)` 持续拉帧渲染。

---

## 二、逆向恢复的固件 Thumb 符号表

`video_player.c` 全程零 libc / 零外部符号未定义，所有固件接口均以绝对 Thumb 地址直接调用（详见 [`symbols/`](../canopus/modules/video-player-o65m/symbols/) 下的 JSON）：

### 1. LVGL `lvx_video_*` 与 Media Graph 控制符号

| 宏定义 | Callable 地址 | Entry 地址 | 作用 |
|---|---:|---:|---|
| `FW_LVX_VIDEO_CREATE` | `0x60aae821` | `0x60aae820` | 创建 `lvx_video` LVGL 控件 |
| `FW_LVX_VIDEO_SET_SRC` | `0x60aae83d` | `0x60aae83c` | 绑定本地媒体文件路径，返回 `src_ctx` |
| `FW_LVX_VIDEO_START` | `0x60aae869` | `0x60aae868` | 启动图管线解码与音频播放 |
| `FW_LVX_VIDEO_STOP` | `0x60aae895` | `0x60aae894` | 停止解码并关闭 `video_adapter` `vtun_fd` |
| `FW_LVX_VIDEO_SEEK` | `0x60aae8d5` | `0x60aae8d4` | 指定毫秒位置跳转 |
| `FW_LVX_VIDEO_PAUSE` | `0x60aae8e9` | `0x60aae8e8` | 暂停解码与音频输出 |
| `FW_LVX_VIDEO_RESUME` | `0x60aae915` | `0x60aae914` | 恢复播放 |
| `FW_LVX_VIDEO_SET_LOOP` | `0x60aae941` | `0x60aae940` | 设置循环模式（`-1` 循环 / `0` 单次） |
| `FW_LVX_VIDEO_SET_EVENT_CB` | `0x60aae955` | `0x60aae954` | 注册媒体状态回调（`1..6`） |
| `FW_LVX_VIDEO_FRAME_CB` | `0x60aae679` | `0x60aae678` | 从 `Vtun_Video` 消费帧并更新 `v+0x74`/`v+0x7c (pts)` |
| `FW_MEDIA_GRAPH_SEND_CMD` | `0x60d8f39d` | `0x60d8f39c` | `media_graph_send_command(target, cmd, arg, res, res_len)` |

### 2. NuttX VFS、BSD Socket、电源与 LVGL v9 核心符号

| 分类 | 符号与 Callable 地址 |
|---|---|
| **NuttX VFS** | `open=0x60b75ffd`, `read=0x60b766cd`, `write=0x60b77a05`, `lseek=0x60b75aa9`, `close=0x60b728b5`, `__errno=0x605f5e95` |
| **BSD Sockets** | `socket=0x60b7b089`, `connect=0x60b54f61`, `send=0x60b5534d`, `recv=0x60b55201`, `setsockopt=0x60b5597d` |
| **堆与 MPU** | `kmm_malloc=0x6060df05`, `mm_initialize=0x6060cd09`, 全局 `ap_uncache` 指针 `*0x61be288c` |
| **电源与屏幕** | `wakelock_create=0x60f0498d`, `wakelock_acquire=0x60f04ae1`, `wakelock_release=0x60f04bad`, `screen_turn_on=0x60f0a5e1` |
| **LVGL v9** | `lv_layer_top=0x609b91d9`, `lv_obj_create=0x609ae2b9`, `lv_obj_delete=0x609b6d41`, `lv_obj_set_size=0x609af875`, `lv_obj_align=0x609afaad`, `lv_obj_add_flag=0x609ae2d9`, `lv_obj_clear_flag=0x609ae385`, `lv_obj_add_event_cb=0x609af391`, `lv_obj_set_local_style_prop=0x609b53b1`, `lv_obj_remove_style_all=0x609b50d1`, `lv_label_create=0x60aa3509`, `lv_label_set_text=0x60aa40b5`, `lv_event_get_code=0x60a5d931`, `lv_event_get_user_data=0x60a5d955`, `lv_timer_create=0x60a616f5`, `lv_timer_del=0x60a61769`, `lvx_style_apply=0x60b4a5bd`, `MISANS_MEDIUM_24=0x61ba53ec` |

> NuttX VFS 与 Socket 关键常量差异：`O_RDONLY=0x0001`、`O_WRONLY=0x0002`、`O_CREAT=0x0004`、`O_TRUNC=0x0020`、`O_NONBLOCK=0x0040`；`SOL_SOCKET=1`、`SO_RCVTIMEO=10`、`SO_SNDTIMEO=14`；`struct vp_timeval` 为两个 64 位字段（`int64_t tv_sec, tv_usec`）。

---

## 三、Route A：零刷机动态 VPU Non-Cacheable 堆切片

原厂预留的 `ap_uncache` 堆过小，无法容纳 `432 × 512` H.264 所需的 VPU 参考帧与 PP 输出缓冲。`video_player.c` 中的 **Route A** 方案无需修改固件镜像，在播放时动态从主堆切出一块 **Non-Cacheable** 内存供 VPU 使用，退出后无损归还：

1. **主堆申请与 32B 对齐**：`vp_apply_route_a_patch()` 通过 `kmm_malloc(0x6060df05)` 按 `5 MB → 4 MB → 3 MB` 顺序申请一段连续缓冲区 `[b0, b1)`（32 字节对齐）。
2. **开中断清理 D-Cache**：遍历 `[b0, b1)` 每 32 字节写入 `DCCIMVAC (0xE000EF70)`，将脏 Cache 刷回物理 RAM 并无效化缓存行（在 `cpsid i` 之前完成，避免长时间关中断阻塞 BLE/系统响应）。
3. **ARMv8.1-M MPU 精确切片（`vp_map_exact_slice_noncacheable()`）**：
   - `cpsid i` 关中断后校验：`R7 (0x63E00007)`、`R8 (0x64000007)` 属性一致且相邻，空闲槽位 **`R15` (`RLAR == 0`)** 可用；同时校验 `[b0, b1)` 严格落在 `R1 (0x61A5F8C0..0x63D73FFF)` 内。
   - 临时关闭 `MPU_CTRL (0xE000ED94)` 并执行 `dsb sy / isb`：
     - 合并相邻同属性的 `R7 + R8` (`0x63E00000..0x64D6FFFF`) 到 `R7`；
     - 收缩 **`R1`** 为 `[0x61A5F8C0 .. b0 - 1]`（维持 Write-Back Cacheable）；
     - 启用 **`R15`** 精确覆盖 `[b0 .. b1 - 1]`，并复用 **`R2`** 的 MAIR 属性作为 **Non-Cacheable** 区域；
     - 启用腾出的 **`R8`** 覆盖 `[b1 .. 0x63D73FFF]`（继承原 `R1` 属性）。
   - 恢复 `MPU_CTRL` 后调用 `mm_initialize("vpu5m", b0, b1 - b0)`（`0x6060cd09`）并将全局 `ap_uncache` 指针 `*0x61be288c` 指向新堆。
4. **退出延迟无损还原（`vp_restore_mpu_cacheable()` / `vp_do_restore_mpu_now()`）**：
   - 保持 `wakelock` 1500 ms 等待 `mediad` 完成异步 VPU 释放，防止系统过早进入深睡；
   - 在 `on_mpu_restore_timer()` 内**先切换回 `g_orig_uncache_heap` 并清零 `R15` (`RLAR=0, RBAR=0`)**，再按原值恢复 `R1/R7/R8`，确保之后熄屏深睡唤醒执行 `xr_mpu_init` 时绝不出现 `R1/R15` 区域重叠错误，最后释放 `wakelock`。

---

## 四、三大退出/系统卡死 Bug 的根因定位与三阶段修复（`v1.0.4 → v1.0.7`）

在实机测试过程中依次暴露了三个典型问题，结合 `/data/log/crash.txt`、`/data/log/last.log` 与 `vela_ap.bin` 反汇编完成逐个根治：

### 1. 播放中直接退出产生刺耳噪声（`v1.0.5` 修复）

- **现象**：不暂停直接点击「退出」瞬间，扬声器发出异常爆音。
- **根因**：`graph.conf` 中 `movie_async@Video0[a1]` 下游只有固定精度 `volume` 与 `amix@mix2`，未配置 `afadext` 淡出滤波器，直接 `FW_LVX_VIDEO_STOP` 会导致末尾 PCM 帧未归零被硬截断。
- **修复**：引入 `request_graceful_exit()` 两阶段退出——点击退出或实体键返回时先调用 `FW_LVX_VIDEO_PAUSE`，将 HUD 文案切为 `"正在退出..."` 并挂起 `250 ms` LVGL 定时器待音频排空后，再调用 `close_video_overlay()` 执行 `STOP` 与销毁控件。

### 2. `Vtun_Video` 被占用 (`errno 111`) 与点击「静音」导致整机卡死（`v1.0.6` 根治）

- **现象**：视频播放（或自然播完 EOF）退出后：
  - 再次点击播放报错 `打开失败: Vtun_video 被占用或格式不支持`；
  - 从表盘下拉点击控制中心「静音」快捷按钮，手表界面彻底冻结必须长按重启。
- **实机日志证据**（`/data/log/crash.txt` & `/data/log/last.log`）：
  - `backlog limit was reached: 1 or 1`（`Vtun_Video` 连接被上一个死会话占满 `errno 111`）；
  - `[  PP] waiting for all frames to be consumed.`；
  - `[241] [key] enqueue_event: msg send failed: -1, errno: 11`。
- **反汇编还原 `mediad (PID 104)` 单线程自死锁完整调用链**：

```text
mediad_main (0x60d9a298)
 └─ media_graph_handler (0x60d9b366)
     └─ ff_filter_graph_run_all (0x60c82e3a)
         └─ decoder_activate (0x60c83b5c, 触发 AVERROR_EOF = 0xdfb9b0bb)
             └─ avcodec_close (0x60c32732) -> ffcodec_close (0x60c5db8e)
                 └─ uapi_vdec_destroy (0x60fff23e) -> pp_destroy (0x60ffecaa)
                     └─ pp_wait_consumed (0x60ffde7c):
                         while (*(uint8_t *)(pp + 0x4b) != 0) pthread_cond_wait(...)
```

- **为什么 `pp->hold_cnt`（`pp + 0x4b`）永远等不到归零**：
  - 下游显示端 `devsink@display`（`ff_vtun_muxer`，`0x60c74cb0..0x60c75024`）仍在 `priv->frame`（`[r4, #0x3c]`）持有着最后一帧待显示的 `AVFrame`。
  - 即使收到对端 `0x01` ACK 且发送队列为空（`0x60c74f60`），或 `video_adapter_close (0x60aaea68)` 关闭 `vtun_fd` 触发 `POLLHUP`（`0x60c75018`），`ff_vtun_muxer` 均未 `av_frame_unref(priv->frame)`。
  - 更致命的是：`devsink@display` 运行在**同一条 `mediad` 线程**内！`mediad` 被 `pp_wait_consumed` 阻塞死等后，下游 `vtun_write_trailer (0x60c74cb0)` 永远得不到调度执行，形成 **100% 单线程自死锁**。
  - 之后用户点击控制中心静音按钮时，`miwear (PID 221)` 的 UI 线程调用 `media_policy`（`MuteMode`, `0x60d95580`）→ `media_proxy_once (0x60d90b76)` → 阻塞 `recv() (0x60b5520e)` 死等已卡死的 `mediad`，直接拖垮整机 UI 线程。
- **零刷机根治方案**：
  - 反汇编 `devsink` `process_command (0x60c8ee4e..0x60c8eece)` 发现其内置 **`"flush"`** 命令会排空 input link FIFO（`0x60c8ee78..0x60c8ee94`），并向 `ff_vtun_muxer` 派发 `AV_APP_TO_DEV_FLUSH ('FLSH' = 0x464c5348, 0x60c74ec0)`，主动调用 `av_frame_free(&priv->frame)` 并清空 `pkt_queue`，触发 `AVBufferRef` 释放回调（`0x60c5de41`）→ `pp_buffer_consumed (0x60ffebec)` → `pp->hold_cnt` 归零。
  - 因此在 `close_video_overlay()` 中、**`FW_LVX_VIDEO_STOP` 之前**同步调用：

```c
media_graph_send_command("devsink@display", "flush", "eos", NULL, 0); /* 0x60d8f39du */
```

  可在停止图前把 `priv->frame` 彻底释放，使 `mediad` 正常收尾退出回到 `poll() (0x60d9a210)`，彻底消除二次播放占用报错与控制中心静音卡死。

### 3. `v1.0.6` 命中原厂 `media_proxy_once` 空指针解引用 BusFault（`v1.0.7` 修复）

- **现象**：`v1.0.6` 执行 `devsink@display` flush 时，`mediad` 已正常释放并恢复空闲，但 `miwear` 调用侧在退出瞬间触发 `BusFault`（`PC = 0x60606308`，`BFAR = 0x00000000`）。
- **根因**：反汇编确认原厂 `media_proxy_once @ 0x60d90cf8` 存在空指针缺陷——当调用方传入 `res_len > 0` 时，函数未检查服务端返回的 `resp_str` 是否为 `NULL` 即直接执行 `strlcpy(res, resp_str, res_len)`；而 `"flush"` 命令的回包 `resp_str == NULL`。
- **修复**：`vp_flush_display_vtun()` 对照原厂调用点（`0x60b4fd66`、`0x60d96566`）传入 **`res = NULL, res_len = 0`**，成功规避 `strlcpy` 空指针解引用，实机退出与后续静音切换均稳定通过。

---

## 五、无线传片与转码实操

### 1. Mac / PC 侧片源转码与 HTTP 服务

```bash
# 转码为手表最佳实践规格 (432x512 H.264 Main L3.1 + AAC 44.1kHz Mono)
ffmpeg -y -i input.mp4 \
  -vf "scale=432:512:force_original_aspect_ratio=decrease,pad=432:512:(ow-iw)/2:(oh-ih)/2:black" \
  -c:v libx264 -profile:v main -level 3.1 -pix_fmt yuv420p -r 30 -bf 0 \
  -c:a aac -ar 44100 -ac 1 -b:a 64k \
  -movflags +faststart \
  video_demo_15s.mp4

# 启动伴生 HTTP/1.0 服务器（默认监听 0.0.0.0:8766）
python3 canopus/modules/video-player-o65m/serve_video.py video_demo_15s.mp4
```

### 2. 手表端拉取地址配置与片源扫描路径

- 模块内置 `30 ms` 非阻塞 LVGL HTTP/1.0 分片下载器，经蓝牙网络共享（`bt-net`）或蜂窝/代理将视频直写 **`/data/video_demo.mp4`**，拉取过程中不阻塞表端 UI 渲染。
- 服务器 IP 解析优先级：
  1. `/data/canopus/m.video_player/server.txt`（内容如 `192.168.1.23:8766`）
  2. `/data/quickapp/files/com.hrv.o65m/hrv_sync_target.txt`（自动复用局域网 IP + 默认端口 `8766`）
  3. 编译期兜底常量 `VP_DEFAULT_SERVER_IP`（端口 `8766`）
- 本地片源按序扫描：`/data/video_demo.mp4`、`/data/video_demo_15s.mp4`、`/data/canopus/r0.video_player/video_demo_15s.mp4`、`/data/canopus/r1.video_player/video_demo_15s.mp4`、`/data/test.mp4`、`/data/video.mp4`。
