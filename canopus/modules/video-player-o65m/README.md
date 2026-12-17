# video_player v2.0.0 — 快应用硬解视频播放能力（o65m 3.110.078）

`video_player.ko` 已改造为面向小米 Vela 快应用的**原生硬件视频播放服务**（Hantro x170 VPU + VG-Lite 2D GPU + `/dev/audio/pcm0p` 音画同步 + 动态 MPU Non-Cacheable VPU 堆）。快应用无需修改固件、无需 `.wasm` 桥接，通过 `@system.file` 即可零拷贝调起全屏或指定区域 `(x, y, w, h)` 的硬解播放。

## 工作机制
- `video_player.ko` 激活后以 150 ms 间隔监听当前调用方目录的 `vp_cmd.json`（每 450 ms 自动发现 `/data/quickapp/files/<包名>/vp_cmd.json` 及全局 `/data/canopus/vp_cmd.json`）。
- 收到指令后立即消费（`unlink`）执行，并以原子方式（`vp_status.tmp` → `rename`）把状态写回调用方同目录的 `vp_status.json`。
- 自动解析快应用沙箱路径：
  - `internal://files/xxx.mp4` → `/data/quickapp/files/<包名>/xxx.mp4`
  - `internal://cache/xxx.mp4` → `/data/quickapp/cache/<包名>/xxx.mp4`
  - 也支持 `/data/...` 绝对路径（禁止 `..`）。

## IPC 指令协议（`vp_cmd.json`）

| `cmd` | 参数 | 说明 |
| --- | --- | --- |
| `ping` | `seq` | 服务探活与刷新 `ttl_sec` 心跳租约，立即返回 `vp_status.json` |
| `play` | `seq`, `path`, 可选 `x`, `y`, `w`, `h`, `hud`, `loop`, `volume`, `touch_pass`, `ttl_sec` | 启动硬解播放（默认全屏 `0,0,432,514`，全屏默认开 HUD，嵌入式默认关 HUD） |
| `pause` / `resume` | `seq` | 暂停 / 恢复播放 |
| `seek` | `seq`, `sec`（绝对秒）或 `delta`（相对秒） | 跳转进度 |
| `volume` | `seq`, `value`（0..100） | 调节 `VolMedia2` 音量 |
| `rect` | `seq`, `x`, `y`, `w`, `h` | 播放中动态移动/缩放浮层，无需重启 VPU |
| `hud` | `seq`, `visible`（0/1） | 显示或隐藏内置 HUD |
| `stop` | `seq` | 优雅退出（`PAUSE` → flush → `STOP` → 延迟 1500 ms 恢复 MPU） |

## 状态回传（`vp_status.json`）
```json
{"service":"video_player","version":"2.0.0","seq":1,"state":"playing","pos":12,"dur":60,"vol":80,"loop":0,"x":0,"y":0,"w":432,"h":514,"err":0,"msg":"ok"}
```
`state` 取值：`idle` | `loading` | `playing` | `paused` | `eof` | `exiting` | `error`。

## 快应用接入
直接复制 `quickapp_sdk/vp_client.js` 到你的快应用工程 `src/common/vp_client.js`：

```js
import VideoCapability from '../common/vp_client.js'

// 1. 初始化并探活
this.vp = new VideoCapability()
this.vp.probe().then(st => { console.log('service online:', !!st) })

// 2. 全屏托管播放（自带 HUD + 退出按钮）
this.vp.play({ path: 'internal://files/demo.mp4', hud: 1, ttlSec: 15 })

// 3. 页面内嵌区域播放（自定义控制条，开启 10s 心跳防僵尸浮层）
this.vp.play({
  path: 'internal://files/demo.mp4',
  x: 16, y: 80, w: 400, h: 225,
  hud: 0, loop: 0, volume: 80, ttlSec: 10
})
this.vp.startPolling(st => { /* 更新快应用进度条与按钮 */ })

// 4. 生命周期必须释放
onHide() { this.vp.destroy() }
onDestroy() { this.vp.destroy() }
```
