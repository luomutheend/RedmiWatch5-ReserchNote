/*
 * Vela QuickApp I/O layer for Canopus Store:
 *   - @system.fetch (manifest JSON & .canopus ArrayBuffer with automatic fallback)
 *   - @system.file  (stage verified .canopus + install_cmd.txt + store_status.json)
 *   - @system.storage (persist source preference & custom Pages URL)
 */

import fetch from '@system.fetch'
import file from '@system.file'
import storage from '@system.storage'
import {
  DEFAULT_PAGES_BASE,
  DEFAULT_GITHUB_RELEASE_BASE,
  buildManifestCandidates,
  resolveModuleUrl,
  parseManifest,
  verifyModulePayload,
  buildInstallCommand,
} from './store_core.js'

const PREFS_KEY = 'canopus_store_prefs_v1'
const CACHE_MANIFEST_URI = 'internal://files/manifest_cache.json'
const STATUS_URI = 'internal://files/store_status.json'
const INSTALL_CMD_URI = 'internal://files/install_cmd.txt'
const STAGE_PREFIX = 'internal://files/stage/'

export function defaultPrefs() {
  return {
    sourceMode: 'auto', // 'auto' | 'pages' | 'github' | 'custom'
    pagesBase: DEFAULT_PAGES_BASE,
    githubBase: DEFAULT_GITHUB_RELEASE_BASE,
    customManifestUrl: '',
  }
}

export function loadPrefs(cb) {
  storage.get({
    key: PREFS_KEY,
    default: '',
    success: (val) => {
      if (!val) {
        cb(defaultPrefs())
        return
      }
      try {
        const parsed = JSON.parse(val)
        cb(Object.assign(defaultPrefs(), parsed || {}))
      } catch (e) {
        cb(defaultPrefs())
      }
    },
    fail: () => cb(defaultPrefs()),
  })
}

export function savePrefs(prefs, cb) {
  const merged = Object.assign(defaultPrefs(), prefs || {})
  storage.set({
    key: PREFS_KEY,
    value: JSON.stringify(merged),
    success: () => { if (cb) cb(true, merged) },
    fail: () => { if (cb) cb(false, merged) },
  })
}

export function readStoreStatus(cb) {
  file.readText({
    uri: STATUS_URI,
    success: (res) => {
      try {
        const obj = JSON.parse((res && res.text) || '{}')
        cb(obj && typeof obj === 'object' ? obj : {})
      } catch (e) {
        cb({})
      }
    },
    fail: () => cb({}),
  })
}

export function readCachedManifest(cb) {
  file.readText({
    uri: CACHE_MANIFEST_URI,
    success: (res) => {
      try {
        const parsed = parseManifest(res.text)
        cb(parsed)
      } catch (e) {
        cb(null)
      }
    },
    fail: () => cb(null),
  })
}

function writeTextOverwrite(uri, text, onDone) {
  file.delete({
    uri,
    complete: () => {
      file.writeText({
        uri,
        text,
        success: () => { if (onDone) onDone(true) },
        fail: (data, code) => { if (onDone) onDone(false, `${code || ''} ${data || ''}`.trim()) },
      })
    },
  })
}

function writeBufferOverwrite(uri, buffer, onDone) {
  file.delete({
    uri,
    complete: () => {
      file.writeArrayBuffer({
        uri,
        buffer,
        success: () => { if (onDone) onDone(true) },
        fail: (data, code) => { if (onDone) onDone(false, `${code || ''} ${data || ''}`.trim()) },
      })
    },
  })
}

export function fetchManifestWithFallback(prefs, cb) {
  const candidates = buildManifestCandidates(prefs)
  if (!candidates.length) {
    cb({ ok: false, error: '未配置可用源' })
    return
  }

  let idx = 0
  const errors = []

  const tryNext = () => {
    if (idx >= candidates.length) {
      cb({ ok: false, error: errors.join(' | ') || '全部源不可达' })
      return
    }
    const cand = candidates[idx++]
    fetch.fetch({
      url: cand.url,
      method: 'GET',
      responseType: 'text',
      header: {
        'Cache-Control': 'no-cache',
      },
      success: (res) => {
        if (!res || (res.code && res.code !== 200)) {
          errors.push(`${cand.label}: HTTP ${res ? res.code : '?'}`)
          tryNext()
          return
        }
        try {
          const text = typeof res.data === 'string' ? res.data : JSON.stringify(res.data)
          const manifest = parseManifest(text)
          writeTextOverwrite(CACHE_MANIFEST_URI, text)
          cb({ ok: true, manifest, activeSource: cand })
        } catch (e) {
          errors.push(`${cand.label}: 解析失败`)
          tryNext()
        }
      },
      fail: (data, code) => {
        errors.push(`${cand.label}: ${code || data || '网络错误'}`)
        tryNext()
      },
    })
  }

  tryNext()
}

export function downloadAndStageModule(mod, activeCandidate, prefs, onProgress, onDone) {
  const urls = resolveModuleUrl(mod, activeCandidate, prefs)
  if (!urls.length) {
    onDone({ ok: false, error: '无有效下载地址' })
    return
  }

  let idx = 0
  const errors = []

  const tryNext = () => {
    if (idx >= urls.length) {
      onDone({ ok: false, error: errors.join(' | ') || '下载失败' })
      return
    }
    const target = urls[idx++]
    if (onProgress) onProgress(`正在从 ${target.label} 下载...`)

    fetch.fetch({
      url: target.url,
      method: 'GET',
      responseType: 'arraybuffer',
      success: (res) => {
        if (!res || (res.code && res.code !== 200)) {
          errors.push(`${target.label}: HTTP ${res ? res.code : '?'}`)
          tryNext()
          return
        }
        if (onProgress) onProgress('正在校验 SHA-256...')
        const check = verifyModulePayload(res.data, mod)
        if (!check.ok) {
          errors.push(`${target.label}: ${check.error}`)
          tryNext()
          return
        }

        if (onProgress) onProgress('正在写入手表缓存...')
        const stageUri = `${STAGE_PREFIX}${mod.id}.canopus`
        const buf = res.data instanceof ArrayBuffer
          ? res.data
          : (res.data.buffer ? res.data.buffer : res.data)

        writeBufferOverwrite(stageUri, buf, (ok, err) => {
          if (!ok) {
            onDone({ ok: false, error: `写入失败: ${err || '未知错误'}` })
            return
          }
          writeTextOverwrite(INSTALL_CMD_URI, buildInstallCommand(mod), (cmdOk) => {
            onDone({
              ok: true,
              source: target.label,
              size: check.size,
              sha256: check.sha256,
              stageUri,
              cmdWritten: cmdOk,
            })
          })
        })
      },
      fail: (data, code) => {
        errors.push(`${target.label}: ${code || data || '网络错误'}`)
        tryNext()
      },
    })
  }

  tryNext()
}

export function clearStoreCache(cb) {
  file.delete({
    uri: CACHE_MANIFEST_URI,
    complete: () => {
      file.delete({
        uri: INSTALL_CMD_URI,
        complete: () => { if (cb) cb(true) },
      })
    },
  })
}
