import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')

async function loadEsm(relPath) {
  const code = fs.readFileSync(path.join(ROOT, relPath), 'utf8')
  return import(`data:text/javascript;base64,${Buffer.from(code, 'utf8').toString('base64')}`)
}

const { parseM3U, resolveUrl } = await loadEsm('src/common/m3u_parser.js')
const { WatchGestureEngine } = await loadEsm('src/common/gesture_engine.js')

test('manifest.json declares required Vela features and 432 designWidth', () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'src/manifest.json'), 'utf8'))
  assert.equal(manifest.package, 'com.iptv.o65m')
  assert.equal(manifest.config.designWidth, 432)
  const feats = manifest.features.map((f) => f.name)
  for (const req of ['system.brightness', 'system.file', 'system.fetch', 'system.storage', 'system.router']) {
    assert.ok(feats.includes(req), `missing feature ${req}`)
  }
})

test('parseM3U parses standard IPTV M3U with attributes, groups, and relative URLs', () => {
  const m3u = [
    '#EXTM3U',
    '#EXTINF:-1 tvg-id="cctv1" tvg-name="CCTV-1" group-title="央视",CCTV-1 综合',
    'http://192.168.1.100:8080/live/cctv1.m3u8',
    '#EXTINF:-1 group-title="卫视",湖南卫视',
    '/live/hunan.m3u8',
    '#EXTGRP:体育',
    '#EXTINF:-1,CCTV-5',
    'cctv5.m3u8'
  ].join('\r\n')

  const res = parseM3U(m3u, 'http://192.168.1.100:8080/streams/iptv.m3u')
  assert.equal(res.kind, 'm3u')
  assert.equal(res.channels.length, 3)
  assert.deepEqual(res.groups, ['央视', '卫视', '体育'])

  assert.equal(res.channels[0].name, 'CCTV-1 综合')
  assert.equal(res.channels[0].group, '央视')
  assert.equal(res.channels[0].url, 'http://192.168.1.100:8080/live/cctv1.m3u8')

  assert.equal(res.channels[1].url, 'http://192.168.1.100:8080/live/hunan.m3u8')
  assert.equal(res.channels[2].group, '体育')
  assert.equal(res.channels[2].url, 'http://192.168.1.100:8080/streams/cctv5.m3u8')
})

test('parseM3U handles HLS master playlist (#EXT-X-STREAM-INF)', () => {
  const master = [
    '#EXTM3U',
    '#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=480x270',
    'low/index.m3u8',
    '#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=720x406',
    'mid/index.m3u8'
  ].join('\n')

  const res = parseM3U(master, 'http://192.168.1.100:8080/hls/master.m3u8')
  assert.equal(res.kind, 'hls_master')
  assert.equal(res.channels.length, 2)
  assert.equal(res.channels[0].resolution, '480x270')
  assert.equal(res.channels[0].url, 'http://192.168.1.100:8080/hls/low/index.m3u8')
})

test('parseM3U treats direct HLS media playlist (.ts segments) as single playable stream', () => {
  const media = [
    '#EXTM3U',
    '#EXT-X-VERSION:3',
    '#EXT-X-TARGETDURATION:4',
    '#EXT-X-MEDIA-SEQUENCE:101',
    '#EXTINF:4.0,',
    'seg101.ts',
    '#EXTINF:4.0,',
    'seg102.ts'
  ].join('\n')

  const res = parseM3U(media, 'http://192.168.1.100:8080/live/cctv1.m3u8')
  assert.equal(res.kind, 'hls_media')
  assert.equal(res.channels.length, 1)
  assert.equal(res.channels[0].url, 'http://192.168.1.100:8080/live/cctv1.m3u8')
  assert.equal(res.channels[0].name, 'cctv1')
})

test('resolveUrl handles protocol-relative and absolute paths', () => {
  assert.equal(resolveUrl('//cdn.example.com/a.m3u8', 'https://tv.local/list.m3u'), 'https://cdn.example.com/a.m3u8')
  assert.equal(resolveUrl('/a/b.ts', 'http://10.0.0.2:8080/x/y.m3u'), 'http://10.0.0.2:8080/a/b.ts')
})

test('WatchGestureEngine ignores left-edge rightward swipe (native Vela back exit)', () => {
  const g = new WatchGestureEngine()
  g.onStart(18, 250, 1000, { brightness: 120, volume: 60 })
  assert.equal(g.onMove(60, 252).type, 'none')
  assert.equal(g.onMove(140, 255).type, 'none')
  assert.equal(g.onEnd(180, 255, 1150).type, 'none')
})

test('WatchGestureEngine center small horizontal swipe switches channels', () => {
  const g = new WatchGestureEngine()
  g.onStart(230, 260, 1000, { brightness: 120, volume: 60 })
  assert.equal(g.onMove(195, 265).type, 'channel_preview')
  assert.equal(g.onEnd(175, 266, 1180).type, 'channel_next')

  g.onStart(190, 260, 2000, { brightness: 120, volume: 60 })
  g.onMove(235, 262)
  assert.equal(g.onEnd(245, 264, 2180).type, 'channel_prev')
})

test('WatchGestureEngine left vertical swipe adjusts brightness smoothly', () => {
  const g = new WatchGestureEngine()
  g.onStart(60, 320, 1000, { brightness: 100, volume: 60 })
  const m1 = g.onMove(62, 220)
  assert.equal(m1.type, 'brightness')
  assert.ok(m1.value > 100 && m1.value <= 255)
  const end = g.onEnd(62, 220, 1200)
  assert.equal(end.type, 'brightness_end')
})

test('WatchGestureEngine right vertical swipe adjusts volume smoothly', () => {
  const g = new WatchGestureEngine()
  g.onStart(370, 200, 1000, { brightness: 100, volume: 70 })
  const m1 = g.onMove(368, 300)
  assert.equal(m1.type, 'volume')
  assert.ok(m1.value < 70 && m1.value >= 0)
  const end = g.onEnd(368, 300, 1200)
  assert.equal(end.type, 'volume_end')
})

test('WatchGestureEngine detects single tap and double tap', () => {
  const g = new WatchGestureEngine()
  g.onStart(216, 257, 1000, {})
  assert.equal(g.onEnd(218, 258, 1080).type, 'tap')

  g.onStart(216, 257, 1200, {})
  assert.equal(g.onEnd(217, 257, 1260).type, 'double_tap')
})
