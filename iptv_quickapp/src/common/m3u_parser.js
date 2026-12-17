/**
 * m3u_parser.js — Zero-dependency M3U / M3U8 parser for Vela QuickApp (o65m)
 *
 * Handles:
 *  1. Standard IPTV M3U playlists (#EXTM3U + #EXTINF:-1 attrs,Title + URL, #EXTGRP)
 *  2. HLS Master Playlists (#EXT-X-STREAM-INF:BANDWIDTH=...,RESOLUTION=...)
 *  3. Direct HLS Media Playlists (#EXT-X-TARGETDURATION / .ts segments) -> returns the source URL as 1 live channel
 *  4. Relative URL resolution against baseUrl
 */

function parseAttributes(attrStr) {
  const attrs = {}
  if (!attrStr) return attrs
  const re = /([a-zA-Z0-9_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s,]*))/g
  let m
  while ((m = re.exec(attrStr)) !== null) {
    const key = m[1].toLowerCase()
    const val = m[2] !== undefined ? m[2] : (m[3] !== undefined ? m[3] : (m[4] || ''))
    attrs[key] = val.trim()
  }
  return attrs
}

export function resolveUrl(rawUrl, baseUrl) {
  const u = String(rawUrl || '').trim()
  if (!u) return ''
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(u)) return u
  if (!baseUrl) return u

  const base = String(baseUrl).trim()
  const m = base.match(/^([a-zA-Z][a-zA-Z0-9+.-]*:\/\/[^/?#]+)(\/[^?#]*)?/)
  if (!m) return u
  const origin = m[1]
  const basePath = m[2] || '/'

  if (u.startsWith('//')) {
    const proto = origin.split(':')[0]
    return `${proto}:${u}`
  }
  if (u.startsWith('/')) {
    return `${origin}${u}`
  }
  const slashIdx = basePath.lastIndexOf('/')
  const dir = slashIdx >= 0 ? basePath.slice(0, slashIdx + 1) : '/'
  return `${origin}${dir}${u}`
}

function fallbackTitleFromUrl(url, index) {
  try {
    const clean = url.split('?')[0].split('#')[0]
    const seg = clean.split('/').filter(Boolean).pop() || ''
    const base = seg.replace(/\.(m3u8?|ts|mp4|flv)$/i, '')
    if (base) return decodeURIComponent(base)
  } catch (e) {}
  return `频道 ${index + 1}`
}

/**
 * Parse M3U or M3U8 text into { kind, channels, groups }.
 * kind: 'm3u' | 'hls_master' | 'hls_media' | 'empty'
 * channel: { id, name, group, url, tvgId, logo, bandwidth, resolution }
 */
export function parseM3U(text, baseUrl = '') {
  const raw = String(text || '').replace(/^\uFEFF/, '')
  const lines = raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  if (lines.length === 0) {
    return { kind: 'empty', channels: [], groups: [] }
  }

  const isMediaPlaylist = lines.some(
    (l) => l.startsWith('#EXT-X-TARGETDURATION') || l.startsWith('#EXT-X-MEDIA-SEQUENCE')
  )
  const isMasterPlaylist = lines.some((l) => l.startsWith('#EXT-X-STREAM-INF'))

  // Direct HLS media playlist (contains .ts/.m4s segments, not channels): play the playlist URL itself
  if (isMediaPlaylist && !isMasterPlaylist) {
    if (!baseUrl) {
      return { kind: 'hls_media', channels: [], groups: [] }
    }
    const ch = {
      id: 0,
      name: fallbackTitleFromUrl(baseUrl, 0),
      group: '直播流',
      url: baseUrl,
      tvgId: '',
      logo: '',
      bandwidth: 0,
      resolution: ''
    }
    return { kind: 'hls_media', channels: [ch], groups: ['直播流'] }
  }

  const channels = []
  const groupSet = new Set()
  let pendingMeta = null
  let pendingGroup = ''

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]

    if (line.startsWith('#EXT-X-STREAM-INF:')) {
      const attrs = parseAttributes(line.slice('#EXT-X-STREAM-INF:'.length))
      const bw = parseInt(attrs.bandwidth || '0', 10) || 0
      const res = attrs.resolution || ''
      const label = res
        ? `${res}${bw ? ` (${Math.round(bw / 1000)}k)` : ''}`
        : (bw ? `${Math.round(bw / 1000)} kbps` : `码流 ${channels.length + 1}`)
      pendingMeta = {
        name: label,
        group: '清晰度',
        tvgId: '',
        logo: '',
        bandwidth: bw,
        resolution: res
      }
      continue
    }

    if (line.startsWith('#EXTINF:')) {
      const body = line.slice('#EXTINF:'.length)
      // Split on the last unquoted comma so attributes containing commas don't break parsing
      let inQuote = false
      let commaIdx = -1
      for (let j = 0; j < body.length; j++) {
        const ch = body[j]
        if (ch === '"') inQuote = !inQuote
        else if (ch === ',' && !inQuote) commaIdx = j
      }
      const metaPart = commaIdx >= 0 ? body.slice(0, commaIdx) : body
      const titlePart = commaIdx >= 0 ? body.slice(commaIdx + 1).trim() : ''
      const attrs = parseAttributes(metaPart)
      const name = titlePart || attrs['tvg-name'] || attrs.name || ''
      const group = attrs['group-title'] || pendingGroup || '默认'
      pendingMeta = {
        name,
        group,
        tvgId: attrs['tvg-id'] || '',
        logo: attrs['tvg-logo'] || '',
        bandwidth: 0,
        resolution: ''
      }
      continue
    }

    if (line.startsWith('#EXTGRP:')) {
      pendingGroup = line.slice('#EXTGRP:'.length).trim()
      if (pendingMeta && (!pendingMeta.group || pendingMeta.group === '默认')) {
        pendingMeta.group = pendingGroup
      }
      continue
    }

    if (line.startsWith('#')) {
      continue
    }

    const url = resolveUrl(line, baseUrl)
    if (!url) {
      pendingMeta = null
      continue
    }

    const meta = pendingMeta || {
      name: '',
      group: pendingGroup || '默认',
      tvgId: '',
      logo: '',
      bandwidth: 0,
      resolution: ''
    }
    const idx = channels.length
    const group = meta.group || '默认'
    groupSet.add(group)
    channels.push({
      id: idx,
      name: meta.name || fallbackTitleFromUrl(url, idx),
      group,
      url,
      tvgId: meta.tvgId || '',
      logo: meta.logo || '',
      bandwidth: meta.bandwidth || 0,
      resolution: meta.resolution || ''
    })
    pendingMeta = null
  }

  return {
    kind: isMasterPlaylist ? 'hls_master' : 'm3u',
    channels,
    groups: Array.from(groupSet)
  }
}
