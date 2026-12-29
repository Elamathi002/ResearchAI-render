import assert from 'node:assert/strict'
import test from 'node:test'
import fs from 'node:fs'
import path from 'node:path'

// Minimal localStorage polyfill for Node environment
const store = new Map()
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
  clear: () => store.clear(),
}

const { apiRequest, clearTokens, getStoredTokens, storeTokens } = await import('../src/api/client.js')

test('token storage and clearing works', () => {
  localStorage.clear()
  storeTokens('access-1', 'refresh-1')
  assert.deepEqual(getStoredTokens(), {
    accessToken: 'access-1',
    refreshToken: 'refresh-1',
  })
  clearTokens()
  assert.deepEqual(getStoredTokens(), {
    accessToken: '',
    refreshToken: '',
  })
})

test('apiRequest attaches bearer token and rotates expired token on 401', async () => {
  localStorage.clear()
  storeTokens('expired-access', 'valid-refresh')

  const calls = []
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, auth: init.headers?.get?.('Authorization') || '' })
    if (url === '/api/v1/dashboard' && calls.length === 1) {
      return new Response(JSON.stringify({ detail: 'Token expired' }), {
        status: 401,
        headers: { 'content-type': 'application/json' },
      })
    }
    if (url === '/api/v1/auth/refresh') {
      return new Response(
        JSON.stringify({ access_token: 'fresh-access', refresh_token: 'fresh-refresh' }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      )
    }
    return new Response(JSON.stringify({ statistics: { total_papers_uploaded: 2 } }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })
  }

  const data = await apiRequest('/dashboard')
  assert.equal(data.statistics.total_papers_uploaded, 2)
  assert.equal(calls.length, 3)
  assert.deepEqual(getStoredTokens(), {
    accessToken: 'fresh-access',
    refreshToken: 'fresh-refresh',
  })
})

test('apiRequest throws clear error message on upstream failure', async () => {
  localStorage.clear()
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: 'Llama endpoint is not configured.' }), {
      status: 503,
      headers: { 'content-type': 'application/json' },
    })

  await assert.rejects(() => apiRequest('/assistant/chat', { method: 'POST', body: '{}' }), {
    message: 'Llama endpoint is not configured.',
  })
})

test('all required frontend pages and components exist', () => {
  const srcDir = path.resolve(import.meta.dirname, '../src')
  const required = [
    'App.jsx',
    'components/LandingPage.jsx',
    'components/AuthModal.jsx',
    'components/Sidebar.jsx',
    'components/DashboardView.jsx',
    'components/DiscoverPapersView.jsx',
    'components/UploadPapersView.jsx',
    'components/LibraryView.jsx',
    'components/AssistantChatView.jsx',
    'components/VoiceAssistantView.jsx',
    'components/AnalysisViews.jsx',
    'components/WorkspaceToolsViews.jsx',
    'components/AccountViews.jsx',
    'components/ChartCard.jsx',
  ]
  for (const rel of required) {
    assert.equal(fs.existsSync(path.join(srcDir, rel)), true, `Missing ${rel}`)
  }
})
