/*
 * Pure helpers for standalone o65m Debug Bridge QuickApp (com.dbg.o65m).
 */

export const DEFAULT_OCT3 = 1
export const DEFAULT_OCT4 = 124
export const DEBUG_STAGE_PORT = 9998
export const DEBUG_TCP_PORT = 9999

export function formatHostIp(oct3, oct4) {
  return `192.168.${oct3}.${oct4}`
}

export function formatStageUrl(oct3, oct4, port = DEBUG_STAGE_PORT) {
  return `http://${formatHostIp(oct3, oct4)}:${port}/debug/bundle`
}

export function formatDefaultTarget(oct3, oct4, port = DEBUG_TCP_PORT) {
  return `${formatHostIp(oct3, oct4)}:${port}`
}

export function validateDebugBundle(bundle) {
  if (!bundle || typeof bundle !== 'object') {
    return { ok: false, error: '调试包为空' }
  }
  if (typeof bundle.bootSh !== 'string' || !bundle.bootSh.trim()) {
    return { ok: false, error: '调试包缺少 bootSh' }
  }
  if (typeof bundle.wasmB64 !== 'string' || !bundle.wasmB64.trim()) {
    return { ok: false, error: '调试包缺少 wasmB64' }
  }
  const bytes = decodeBase64ToBytes(bundle.wasmB64)
  if (bytes.length < 8 || bytes[0] !== 0x00 || bytes[1] !== 0x61 || bytes[2] !== 0x73 || bytes[3] !== 0x6d) {
    return { ok: false, error: 'debug_agent.wasm 魔数无效' }
  }
  return { ok: true, bytes }
}

export function decodeBase64ToBytes(b64) {
  const lut = new Int16Array(128)
  for (let i = 0; i < 128; i++) lut[i] = -1
  const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
  for (let i = 0; i < 64; i++) lut[chars.charCodeAt(i)] = i

  const clean = String(b64 || '').replace(/[^A-Za-z0-9+/=]/g, '')
  const len = clean.length
  if (len === 0) return new Uint8Array(0)
  let pad = 0
  if (len >= 2 && clean[len - 1] === '=') pad++
  if (len >= 2 && clean[len - 2] === '=') pad++
  const outLen = Math.max(0, ((len * 3) >> 2) - pad)
  const out = new Uint8Array(outLen)
  let p = 0
  for (let i = 0; i < len; i += 4) {
    const a = lut[clean.charCodeAt(i) & 127]
    const b = i + 1 < len ? lut[clean.charCodeAt(i + 1) & 127] : 0
    const c = i + 2 >= len || clean[i + 2] === '=' ? 0 : lut[clean.charCodeAt(i + 2) & 127]
    const d = i + 3 >= len || clean[i + 3] === '=' ? 0 : lut[clean.charCodeAt(i + 3) & 127]
    const trip = (a << 18) | (b << 12) | (c << 6) | d
    if (p < out.length) out[p++] = (trip >> 16) & 0xff
    if (p < out.length) out[p++] = (trip >> 8) & 0xff
    if (p < out.length) out[p++] = trip & 0xff
  }
  return out
}
