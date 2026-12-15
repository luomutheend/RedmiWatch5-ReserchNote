# `video_player` (`v1.0.7`) — o65m Hardware H.264/AAC Video Player

Canopus ABI v2 native module (`target: redmi-watch-5-esim-3.110.078`) that plays MP4 (`H.264 + AAC`) videos directly on **REDMI Watch 5 eSIM (`o65m`, FW `3.110.078`)** using the watch's built-in **Hantro x170 VPU** (`/dev/hx170dec`), **VG-Lite 2D GPU**, and **Audio PCM** (`/dev/audio/pcm0p`) pipeline, with a built-in non-blocking `bt-net` / Wi-Fi HTTP/1.0 puller.

- Prebuilt package: [`../../video_player-1.0.7.canopus`](../../video_player-1.0.7.canopus)
- Research & reverse-engineering writeup: [`../../../analysis/VIDEO-PLAYER-O65M.md`](../../../analysis/VIDEO-PLAYER-O65M.md)
- Recovered Thumb symbol descriptors (`15` JSONs): [`symbols/`](symbols/)

## Key Features (`v1.0.7`)

1. **Native Hardware Media Pipeline (`lvx_video_*`)**:
   - Drives LVGL v9 `lvx_video_create` / `lvx_video_set_src` / `lvx_video_start` / `lvx_video_pause` / `lvx_video_resume` / `lvx_video_stop` with a 33 ms `lvx_video_frame_cb` pump loop and A/V sync against `/dev/audio/pcm0p`.
2. **Zero-Flash Dynamic VPU Uncacheable Heap (Route A)**:
   - Allocates a 3–5 MB aligned buffer from main heap (`kmm_malloc`) on playback, cleans/invalidates D-Cache (`DCCIMVAC`), merges MPU R7+R8, splits R1 around `[b0, b1)`, maps `[b0, b1)` Non-Cacheable in free MPU R15 (`mm_initialize("vpu5m", ...)`), and swaps `*0x61be288c`.
   - Restores `*0x61be288c` and MPU R1/R7/R8/R15 cleanly via a 1500 ms timer before releasing the wakelock, keeping deep-sleep `xr_mpu_init` safe.
3. **Clean Exit Without Audio Pop, `Vtun_Video` Lockout, or Mute Hang**:
   - Two-stage `request_graceful_exit()`: issues `FW_LVX_VIDEO_PAUSE` + 250 ms drain before teardown to avoid audio click/pop on exit.
   - Calls `media_graph_send_command("devsink@display", "flush", "eos", NULL, 0)` (`0x60d8f39du`) prior to `FW_LVX_VIDEO_STOP` so `ff_vtun_muxer` releases `priv->frame`, preventing `mediad` (`PID 104`) from self-deadlocking in `pp_wait_consumed` (`0x60ffde7c`) — fixing both `Vtun_Video` occupied (`errno 111`) on replay and Control Center **Mute** hangs.
4. **Built-in Non-Blocking HTTP/1.0 Pull (`bt-net` / Wi-Fi)**:
   - Pulls `/video_demo_15s.mp4` into `/data/video_demo.mp4` over a 30 ms LVGL timer without stalling UI rendering.
   - Server IP order of precedence:
     1. `/data/canopus/m.video_player/server.txt` (e.g. `192.168.1.23:8766`)
     2. `/data/quickapp/files/com.hrv.o65m/hrv_sync_target.txt` (reuses host IP with port `8766`)
     3. Built-in fallback `VP_DEFAULT_SERVER_IP` (`:8766`)

## Video Transcode Recommendations (`ffmpeg`)

```bash
ffmpeg -y -i input.mp4 \
  -vf "scale=432:512:force_original_aspect_ratio=decrease,pad=432:512:(ow-iw)/2:(oh-ih)/2:black" \
  -c:v libx264 -profile:v main -level 3.1 -pix_fmt yuv420p -r 30 -bf 0 \
  -c:a aac -ar 44100 -ac 1 -b:a 64k \
  -movflags +faststart \
  video_demo_15s.mp4
```

Or generate a 15-second synthetic test clip (`432x512` H.264 + AAC) directly:

```bash
ffmpeg -y -f lavfi -i testsrc2=size=432x512:rate=30:duration=15 \
  -f lavfi -i sine=frequency=440:sample_rate=44100:duration=15 \
  -c:v libx264 -profile:v main -level 3.1 -pix_fmt yuv420p -bf 0 \
  -c:a aac -ac 1 -b:a 64k -movflags +faststart \
  video_demo_15s.mp4
```

## Build, Serve & Install

```bash
# 1. Build & package with Canopus CLI (from Canopus repo root)
canopus build --manifest path/to/video-player-o65m/Canopus.toml
canopus package --manifest path/to/video-player-o65m/Canopus.toml \
  --output video_player-1.0.7.canopus

# 2. Install onto REDMI Watch 5 eSIM over BLE L2 0x43 (canopus-push or AstroBox)
canopus-push install video_player-1.0.7.canopus

# 3. Serve your .mp4 on port 8766 for on-watch pull (tap「从 Mac 网络拉取视频」)
python3 serve_video.py video_demo_15s.mp4
```
