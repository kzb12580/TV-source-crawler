// Cloudflare Worker: return pre-generated Base58 / JSON video source subscription.
//
// Why pre-generated?
// Base58 encoding a large sources.json inside Worker can exceed Cloudflare CPU limits
// (Error 1102). The crawler now generates *.base58.txt in GitHub Actions.
// This Worker only fetches and caches that text, so it is fast and stable.
//
// Usage:
//   /?url=https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.json
//   /?url=https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main/sources.m3u8.normal.json
//   /?url=...&raw=1 -> corresponding *.compact.json
//   /?file=base58 | compact | json | normal | adult | m3u8 | m3u8.normal | m3u8.adult

const RAW_BASE = 'https://raw.githubusercontent.com/kzb12580/TV-source-crawler/main'
const CDN_BASE = 'https://cdn.jsdelivr.net/gh/kzb12580/TV-source-crawler@main'
const DEFAULT_CACHE_TTL = 3600

const KNOWN_PREFIXES = [
  'sources',
  'sources.normal',
  'sources.adult',
  'sources.m3u8',
  'sources.m3u8.normal',
  'sources.m3u8.adult',
]

export default {
  async fetch(request, env, ctx) {
    return handleRequest(request, env, ctx)
  }
}

if (typeof addEventListener === 'function') {
  addEventListener('fetch', event => {
    event.respondWith(handleRequest(event.request, {}, event))
  })
}

async function handleRequest(request, env = {}, ctx = {}) {
  try {
    if (request.method === 'OPTIONS') return corsResponse('', 204)
    if (request.method !== 'GET' && request.method !== 'HEAD') {
      return corsResponse('Method Not Allowed', 405)
    }

    const url = new URL(request.url)
    const token = url.searchParams.get('token') || request.headers.get('x-access-token')
    if (env.ACCESS_TOKEN && token !== env.ACCESS_TOKEN) {
      return corsResponse('Unauthorized', 401)
    }

    const file = (url.searchParams.get('file') || '').toLowerCase()
    const raw = ['1', 'true', 'yes'].includes((url.searchParams.get('raw') || '').toLowerCase())
    const sourceParam = url.searchParams.get('url') || ''
    const cacheTtl = Number(env.CACHE_TTL || DEFAULT_CACHE_TTL)

    const resolved = resolveUpstream({ file, raw, sourceParam, env })
    if (!resolved.ok) return corsResponse(resolved.message, resolved.status)

    let { upstreamUrl, fallbackUrl, contentType, encoded, mode } = resolved

    const cacheKey = new Request(
      `${url.origin}${url.pathname}?mode=${mode}&raw=${raw ? 1 : 0}&src=${encodeURIComponent(sourceParam || file || 'default')}`
    )
    const cached = await caches.default.match(cacheKey)
    if (cached) return withCors(cached)

    let upstream = await fetchSource(upstreamUrl, contentType, cacheTtl)
    if (!upstream.ok && fallbackUrl) {
      upstream = await fetchSource(fallbackUrl, contentType, cacheTtl)
      if (upstream.ok) upstreamUrl = fallbackUrl
    }

    if (!upstream.ok) {
      return corsResponse(`Failed to fetch source file: HTTP ${upstream.status}`, 502)
    }

    const body = await upstream.text()
    const response = corsResponse(body.trim() + '\n', 200, {
      'Content-Type': contentType,
      'Cache-Control': `public, max-age=${cacheTtl}`,
      'X-Source-URL': upstreamUrl,
      'X-Encoded': encoded,
    })

    const put = caches.default.put(cacheKey, response.clone())
    if (ctx.waitUntil) ctx.waitUntil(put)
    else await put.catch(() => {})

    return response
  } catch (error) {
    return corsResponse(`Error: ${error && error.message ? error.message : String(error)}`, 500)
  }
}

function prefixToTarget(prefix, raw, env, asFullJson = false) {
  const filename = asFullJson
    ? `${prefix}.json`
    : raw
      ? `${prefix}.compact.json`
      : `${prefix}.base58.txt`
  const envKey = prefix === 'sources' && !asFullJson
    ? (raw ? 'COMPACT_URL' : 'BASE58_URL')
    : (prefix === 'sources' && asFullJson ? 'JSON_URL' : '')
  const upstreamUrl = (envKey && env[envKey]) || `${RAW_BASE}/${filename}`
  const fallbackUrl = `${CDN_BASE}/${filename}`
  const contentType = asFullJson || raw
    ? 'application/json; charset=utf-8'
    : 'text/plain; charset=utf-8'
  const encoded = asFullJson || raw ? 'none' : 'base58'
  const mode = `${prefix}-${asFullJson ? 'json' : raw ? 'compact' : 'base58'}`
  return { ok: true, upstreamUrl, fallbackUrl, contentType, encoded, mode }
}

function resolveUpstream({ file, raw, sourceParam, env }) {
  if (sourceParam) {
    const source = validateSourceParam(sourceParam)
    if (!source.ok) return source
    if (source.kind === 'prefix-json') {
      return prefixToTarget(source.prefix, raw, env, false)
    }
    if (source.kind === 'base58') {
      return {
        ok: true,
        upstreamUrl: source.url,
        fallbackUrl: source.url.replace(RAW_BASE, CDN_BASE),
        contentType: 'text/plain; charset=utf-8',
        encoded: 'base58',
        mode: `${source.prefix}-base58-url`,
      }
    }
    return { ok: false, status: 400, message: 'Only TV-source-crawler sources*.json/base58 URLs are supported' }
  }

  if (!file || file === 'base58') return prefixToTarget('sources', raw, env, false)
  if (file === 'compact') return prefixToTarget('sources', true, env, false)
  if (file === 'json') return prefixToTarget('sources', true, env, true)

  const fileMap = {
    'normal': 'sources.normal',
    'adult': 'sources.adult',
    'm3u8': 'sources.m3u8',
    'm3u8.normal': 'sources.m3u8.normal',
    'm3u8.adult': 'sources.m3u8.adult',
  }
  if (fileMap[file]) {
    return prefixToTarget(fileMap[file], raw, env, false)
  }

  return {
    ok: false,
    status: 400,
    message: 'Invalid file parameter. Use base58, compact, json, normal, adult, m3u8, m3u8.normal, m3u8.adult, or raw=1.',
  }
}

function validateSourceParam(input) {
  let url
  try {
    url = new URL(input)
  } catch {
    return { ok: false, status: 400, message: 'Invalid url parameter' }
  }

  if (url.protocol !== 'https:') {
    return { ok: false, status: 400, message: 'Only https source URLs are allowed' }
  }

  const isRaw = url.hostname === 'raw.githubusercontent.com'
  const isJsDelivr = url.hostname === 'cdn.jsdelivr.net'
  if (!isRaw && !isJsDelivr) {
    return { ok: false, status: 403, message: `Source host not allowed: ${url.hostname}` }
  }

  const normalizedPath = url.pathname.replace('/refs/heads/main/', '/main/')
  if (!normalizedPath.includes('/kzb12580/TV-source-crawler/')) {
    return { ok: false, status: 403, message: 'Only kzb12580/TV-source-crawler source URLs are allowed' }
  }

  for (const prefix of [...KNOWN_PREFIXES].sort((a, b) => b.length - a.length)) {
    if (normalizedPath.endsWith(`/${prefix}.json`) || normalizedPath.endsWith(`/${prefix}.compact.json`)) {
      return { ok: true, kind: 'prefix-json', prefix, url: url.toString() }
    }
    if (normalizedPath.endsWith(`/${prefix}.base58.txt`)) {
      return { ok: true, kind: 'base58', prefix, url: url.toString().replace('/refs/heads/main/', '/main/') }
    }
  }

  return { ok: false, status: 400, message: 'Unsupported TV-source-crawler source file' }
}

function fetchSource(upstreamUrl, contentType, cacheTtl) {
  return fetch(upstreamUrl, {
    headers: {
      'Accept': contentType,
      'User-Agent': 'TV-source-crawler-worker/2.2',
    },
    cf: { cacheTtl, cacheEverything: true },
  })
}

function corsResponse(body, status = 200, headers = {}) {
  return new Response(body, {
    status,
    headers: {
      ...headers,
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-Access-Token',
    },
  })
}

function withCors(response) {
  const headers = new Headers(response.headers)
  headers.set('Access-Control-Allow-Origin', '*')
  headers.set('Access-Control-Allow-Methods', 'GET, HEAD, OPTIONS')
  headers.set('Access-Control-Allow-Headers', 'Content-Type, X-Access-Token')
  return new Response(response.body, { status: response.status, statusText: response.statusText, headers })
}
