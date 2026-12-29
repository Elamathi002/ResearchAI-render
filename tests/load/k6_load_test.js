import http from 'k6/http'
import { check, sleep } from 'k6'

const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000'
const EMAIL = __ENV.TEST_EMAIL || ''
const PASSWORD = __ENV.TEST_PASSWORD || ''

export const options = {
  stages: [
    { duration: '30s', target: 10 },
    { duration: '1m', target: 25 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.02'],
    http_req_duration: ['p(95)<1500'],
  },
}

export function setup() {
  if (!EMAIL || !PASSWORD) {
    return { token: null }
  }
  const res = http.post(
    `${BASE_URL}/api/v1/auth/login`,
    JSON.stringify({ email: EMAIL, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' } }
  )
  if (res.status !== 200) {
    return { token: null }
  }
  return { token: res.json('access_token') }
}

export default function (data) {
  const health = http.get(`${BASE_URL}/api/v1/health`)
  check(health, { 'health 200': (r) => r.status === 200 })

  const ready = http.get(`${BASE_URL}/api/v1/health/ready`)
  check(ready, { 'ready 200': (r) => r.status === 200 })

  const headers = data.token ? { Authorization: `Bearer ${data.token}` } : {}
  if (data.token) {
    const dash = http.get(`${BASE_URL}/api/v1/dashboard`, { headers })
    check(dash, { 'dashboard 200': (r) => r.status === 200 })

    const docs = http.get(`${BASE_URL}/api/v1/documents`, { headers })
    check(docs, { 'documents 200': (r) => r.status === 200 })

    const sub = http.get(`${BASE_URL}/api/v1/subscription`, { headers })
    check(sub, { 'subscription 200': (r) => r.status === 200 })
  }

  sleep(1)
}
