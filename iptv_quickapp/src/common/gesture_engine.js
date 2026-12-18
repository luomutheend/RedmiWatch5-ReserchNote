/**
 * gesture_engine.js — Fullscreen watch gesture router for o65m (432x514)
 *
 * Zones (432px wide):
 *  - Left-edge native-back guard: startX < 44 AND rightward horizontal swipe -> ignored ('native_back')
 *  - Left vertical zone (startX < 132): vertical swipe -> brightness (1..255)
 *  - Right vertical zone (startX > 300): vertical swipe -> volume (0..100)
 *  - Center horizontal zone (96 <= startX <= 336): small left/right swipe (|dx| >= 38) -> channel_next / channel_prev
 *  - Tap (|dx| < 18 && |dy| < 18 && dt < 350ms): single tap -> 'tap', double tap (< 320ms) -> 'double_tap'
 */

export const SCREEN_W = 432
export const SCREEN_H = 514

export const LEFT_EDGE_GUARD = 44
export const LEFT_ZONE_MAX = 132
export const RIGHT_ZONE_MIN = 300
export const CENTER_X_MIN = 96
export const CENTER_X_MAX = 336

const VERT_LOCK_PX = 16
const HORIZ_TRIGGER_PX = 38
const DIRECTION_RATIO = 1.45
const FULL_DRAG_PX = 260
const TAP_MAX_MOVE = 18
const TAP_MAX_MS = 350
const DOUBLE_TAP_MS = 320

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v))
}

export class WatchGestureEngine {
  constructor(opts = {}) {
    this.screenW = opts.screenW || SCREEN_W
    this.screenH = opts.screenH || SCREEN_H
    this.reset()
    this._lastTapTs = 0
  }

  reset() {
    this.active = false
    this.mode = 'none' // 'none' | 'native_back' | 'brightness' | 'volume' | 'channel_pending'
    this.startX = 0
    this.startY = 0
    this.lastX = 0
    this.lastY = 0
    this.startTs = 0
    this.startBrightness = 128
    this.startVolume = 70
  }

  onStart(x, y, nowMs, state = {}) {
    this.active = true
    this.mode = 'none'
    this.startX = x
    this.startY = y
    this.lastX = x
    this.lastY = y
    this.startTs = nowMs
    this.startBrightness = clamp(
      typeof state.brightness === 'number' ? state.brightness : 128,
      1,
      255
    )
    this.startVolume = clamp(
      typeof state.volume === 'number' ? state.volume : 70,
      0,
      100
    )
    return { type: 'none' }
  }

  onMove(x, y) {
    if (!this.active) return { type: 'none' }
    this.lastX = x
    this.lastY = y
    const dx = x - this.startX
    const dy = y - this.startY
    const adx = Math.abs(dx)
    const ady = Math.abs(dy)

    if (this.mode === 'native_back') {
      return { type: 'none' }
    }

    if (this.mode === 'none') {
      // Never fight Vela's left-edge swipe-back exit gesture
      if (this.startX < LEFT_EDGE_GUARD && dx > 12 && adx >= ady) {
        this.mode = 'native_back'
        return { type: 'none' }
      }

      // Left zone vertical -> brightness
      if (this.startX < LEFT_ZONE_MAX && ady >= VERT_LOCK_PX && ady > adx * DIRECTION_RATIO) {
        this.mode = 'brightness'
      }
      // Right zone vertical -> volume
      else if (this.startX > RIGHT_ZONE_MIN && ady >= VERT_LOCK_PX && ady > adx * DIRECTION_RATIO) {
        this.mode = 'volume'
      }
      // Center horizontal -> channel switch (emitted on touch end)
      else if (
        this.startX >= CENTER_X_MIN &&
        this.startX <= CENTER_X_MAX &&
        adx >= 18 &&
        adx > ady * DIRECTION_RATIO
      ) {
        this.mode = 'channel_pending'
        return { type: 'channel_preview', direction: dx < 0 ? 'next' : 'prev', dx }
      }
    }

    if (this.mode === 'brightness') {
      // Swipe up (dy < 0) increases brightness
      const delta = Math.round((-dy / FULL_DRAG_PX) * 254)
      const value = clamp(this.startBrightness + delta, 1, 255)
      const pct = Math.round(((value - 1) / 254) * 100)
      return { type: 'brightness', value, pct }
    }

    if (this.mode === 'volume') {
      // Swipe up (dy < 0) increases volume
      const delta = Math.round((-dy / FULL_DRAG_PX) * 100)
      const value = clamp(this.startVolume + delta, 0, 100)
      return { type: 'volume', value, pct: value }
    }

    if (this.mode === 'channel_pending') {
      return { type: 'channel_preview', direction: dx < 0 ? 'next' : 'prev', dx }
    }

    return { type: 'none' }
  }

  onEnd(x, y, nowMs) {
    if (!this.active) return { type: 'none' }
    const endX = typeof x === 'number' ? x : this.lastX
    const endY = typeof y === 'number' ? y : this.lastY
    const dx = endX - this.startX
    const dy = endY - this.startY
    const adx = Math.abs(dx)
    const ady = Math.abs(dy)
    const dt = Math.max(0, (nowMs || this.startTs) - this.startTs)
    const mode = this.mode
    this.active = false
    this.mode = 'none'

    if (mode === 'native_back') {
      return { type: 'none' }
    }

    if (mode === 'brightness' || mode === 'volume') {
      return { type: `${mode}_end` }
    }

    if (
      (mode === 'channel_pending' || mode === 'none') &&
      this.startX >= CENTER_X_MIN &&
      this.startX <= CENTER_X_MAX &&
      adx >= HORIZ_TRIGGER_PX &&
      adx > ady * DIRECTION_RATIO
    ) {
      return { type: dx < 0 ? 'channel_next' : 'channel_prev', dx }
    }

    if (adx < TAP_MAX_MOVE && ady < TAP_MAX_MOVE && dt < TAP_MAX_MS) {
      if (this._lastTapTs > 0 && nowMs - this._lastTapTs <= DOUBLE_TAP_MS) {
        this._lastTapTs = 0
        return { type: 'double_tap' }
      }
      this._lastTapTs = nowMs
      return { type: 'tap' }
    }

    return { type: 'none' }
  }
}
