/**
 * iptv_store.js — Storage, upstream M3U fetch & local cache helper for iptv_quickapp
 */

import storage from '@system.storage'
import file from '@system.file'
import fetch from '@system.fetch'
import { parseM3U } from './m3u_parser.js'

const KEY_M3U_URL = 'iptv_m3u_url'
const KEY_LAST_IDX = 'iptv_last_idx'
const KEY_VOLUME = 'iptv_volume'
const KEY_BRIGHTNESS = 'iptv_brightness'

const CACHE_M3U_URI = 'internal://files/playlist.m3u'
const CUSTOM_URL_URI = 'internal://files/m3u_url.txt'
const DEFAULT_M3U_URL = 'http://192.168.1.100:8080/iptv.m3u'

function storageGet(key, fallback = '') {
  return new Promise((resolve) => {
    try {
      storage.get({
        key,
        default: fallback,
        success: (val) => resolve(val !== undefined && val !== null ? String(val) : fallback),
        fail: () => resolve(fallback)
      })
    } catch (e) {
      resolve(fallback)
    }
  })
}

function storageSet(key, value) {
  return new Promise((resolve) => {
    try {
      storage.set({
        key,
        value: String(value),
        success: () => resolve(true),
        fail: () => resolve(false)
      })
    } catch (e) {
      resolve(false)
    }
  })
}

function readTextFile(uri) {
  return new Promise((resolve) => {
    try {
      file.readText({
        uri,
        success: (res) => resolve(res && res.text ? res.text : ''),
        fail: () => resolve('')
      })
    } catch (e) {
      resolve('')
    }
  })
}

function writeTextFile(uri, text) {
  return new Promise((resolve) => {
    try {
      file.writeText({
        uri,
        text: String(text || ''),
        success: () => resolve(true),
        fail: () => resolve(false)
      })
    } catch (e) {
      resolve(false)
    }
  })
}

function fetchText(url) {
  return new Promise((resolve, reject) => {
    try {
      fetch.fetch({
        url,
        method: 'GET',
        responseType: 'text',
        header: {
          'User-Agent': 'o65m-IPTV/1.0'
        },
        success: (res) => {
          if (res && res.code >= 200 && res.code < 400 && typeof res.data === 'string') {
            resolve(res.data)
          } else {
            reject(new Error(`HTTP ${res ? res.code : 'ERR'}`))
          }
        },
        fail: (data, code) => reject(new Error(`NET ${code || data || 'ERR'}`))
      })
    } catch (e) {
      reject(e)
    }
  })
}

export async function getM3uUrl() {
  // Allow user to push a plain URL to internal://files/m3u_url.txt for instant config
  const fileUrl = (await readTextFile(CUSTOM_URL_URI)).trim()
  if (fileUrl && /^https?:\/\//i.test(fileUrl)) {
    await storageSet(KEY_M3U_URL, fileUrl)
    return fileUrl
  }
  const saved = (await storageGet(KEY_M3U_URL, '')).trim()
  return saved || DEFAULT_M3U_URL
}

export async function setM3uUrl(url) {
  const clean = String(url || '').trim()
  if (!clean) return false
  await storageSet(KEY_M3U_URL, clean)
  await writeTextFile(CUSTOM_URL_URI, clean)
  return true
}

export async function getPrefs() {
  const [idxStr, volStr, briStr] = await Promise.all([
    storageGet(KEY_LAST_IDX, '0'),
    storageGet(KEY_VOLUME, '75'),
    storageGet(KEY_BRIGHTNESS, '150')
  ])
  return {
    lastIndex: Math.max(0, parseInt(idxStr, 10) || 0),
    volume: Math.max(0, Math.min(100, parseInt(volStr, 10) || 75)),
    brightness: Math.max(1, Math.min(255, parseInt(briStr, 10) || 150))
  }
}

export function saveLastIndex(idx) {
  return storageSet(KEY_LAST_IDX, Math.max(0, Math.round(idx)))
}

export function saveVolume(vol) {
  return storageSet(KEY_VOLUME, Math.max(0, Math.min(100, Math.round(vol))))
}

export function saveBrightness(bri) {
  return storageSet(KEY_BRIGHTNESS, Math.max(1, Math.min(255, Math.round(bri))))
}

export async function loadCachedPlaylist(baseUrl) {
  const txt = await readTextFile(CACHE_M3U_URI)
  if (!txt) return { kind: 'empty', channels: [], groups: [], source: 'none' }
  const parsed = parseM3U(txt, baseUrl)
  return Object.assign(parsed, { source: 'cache' })
}

export async function refreshPlaylist(url) {
  const targetUrl = String(url || '').trim()
  if (!targetUrl) {
    return { kind: 'empty', channels: [], groups: [], source: 'error', error: '未设置订阅地址' }
  }
  const txt = await fetchText(targetUrl)
  const parsed = parseM3U(txt, targetUrl)
  if (parsed.channels.length > 0) {
    await writeTextFile(CACHE_M3U_URI, txt)
  }
  return Object.assign(parsed, { source: 'network' })
}
