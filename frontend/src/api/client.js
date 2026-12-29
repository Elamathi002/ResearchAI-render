const ACCESS_KEY = 'researchai_access_token'
const REFRESH_KEY = 'researchai_refresh_token'

export function getStoredTokens() {
  return {
    accessToken: localStorage.getItem(ACCESS_KEY) || '',
    refreshToken: localStorage.getItem(REFRESH_KEY) || '',
  }
}

export function storeTokens(accessToken, refreshToken) {
  if (accessToken) localStorage.setItem(ACCESS_KEY, accessToken)
  if (refreshToken) localStorage.setItem(REFRESH_KEY, refreshToken)
}

export function clearTokens() {
  localStorage.removeItem(ACCESS_KEY)
  localStorage.removeItem(REFRESH_KEY)
}

async function refreshAccessToken() {
  const { refreshToken } = getStoredTokens()
  if (!refreshToken) return null

  const response = await fetch('/api/v1/auth/refresh', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshToken }),
  })
  if (!response.ok) {
    clearTokens()
    return null
  }
  const data = await response.json()
  storeTokens(data.access_token, data.refresh_token)
  return data.access_token
}

export async function apiRequest(path, options = {}) {
  const { accessToken } = getStoredTokens()
  const headers = new Headers(options.headers || {})
  const timeoutMs = options.timeoutMs || 120000
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
  const { timeoutMs: _timeoutMs, ...fetchOptions } = options

  if (!(options.body instanceof FormData) && !headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json')
  }
  if (accessToken && !options.skipAuth) {
    headers.set('Authorization', `Bearer ${accessToken}`)
  }

  let response
  try {
    response = await fetch(`/api/v1${path}`, { ...fetchOptions, headers, signal: controller.signal })
  } catch (error) {
    if (error.name === 'AbortError') {
      throw new Error(`Request timed out after ${timeoutMs / 1000} seconds`)
    }
    throw new Error('Unable to reach the ResearchAI API.')
  } finally {
    clearTimeout(timeoutId)
  }

  if (response.status === 401 && !options.skipAuth && !options._retried) {
    const newAccess = await refreshAccessToken()
    if (newAccess) {
      headers.set('Authorization', `Bearer ${newAccess}`)
      response = await fetch(`/api/v1${path}`, { ...options, headers, _retried: true })
    }
  }

  if (options.rawResponse) {
    if (!response.ok) {
      const errText = await response.text()
      throw new Error(errText || `Request failed (${response.status})`)
    }
    return response
  }

  const contentType = response.headers.get('content-type') || ''
  const payload = contentType.includes('application/json') ? await response.json() : await response.text()

  if (!response.ok) {
    const detail =
      typeof payload === 'object' && payload !== null
        ? payload.detail || payload.message || JSON.stringify(payload)
        : String(payload || `Request failed (${response.status})`)
    const err = new Error(detail)
    err.status = response.status
    throw err
  }

  return payload
}

export async function downloadAuthenticatedFile(path, filename) {
  const { accessToken } = getStoredTokens()
  const response = await fetch(`/api/v1${path}`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  })
  if (!response.ok) {
    let msg = `Download failed (${response.status})`
    try {
      const data = await response.json()
      if (data?.detail) msg = data.detail
    } catch {
      // ignore non-json
    }
    throw new Error(msg)
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}
