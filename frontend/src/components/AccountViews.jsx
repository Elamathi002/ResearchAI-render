import { useCallback, useEffect, useState } from 'react'
import { Check, ShieldCheck } from 'lucide-react'
import { apiRequest } from '../api/client'

export function SubscriptionView() {
  const [subData, setSubData] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const loadSubscription = useCallback(async () => {
    try {
      const data = await apiRequest('/subscription')
      setSubData(data)
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadInitialSubscription() {
      try {
        const data = await apiRequest('/subscription')
        if (!cancelled) setSubData(data)
      } catch (err) {
        if (!cancelled) setError(err.message)
      }
    }
    void loadInitialSubscription()
    return () => {
      cancelled = true
    }
  }, [])

  async function selectPlan(planKey) {
    setError('')
    setNotice('')
    try {
      const res = await apiRequest('/subscription/checkout', {
        method: 'POST',
        body: JSON.stringify({ plan: planKey }),
      })
      if (res.checkout_url) {
        window.location.href = res.checkout_url
        return
      }
      setNotice(`Plan updated to ${planKey}.`)
      await loadSubscription()
    } catch (err) {
      setError(err.message)
    }
  }

  const plans = subData?.plans || {}

  return (
    <div className="page-stack">
      <div className="panel padded">
        <div className="panel-head-inline">
          <div>
            <p className="eyebrow">Billing &amp; Quotas</p>
            <h3>Subscription Plans</h3>
          </div>
          {subData && (
            <span className="pill-badge">
              Current Plan: {subData.current_plan.toUpperCase()} ({subData.status})
            </span>
          )}
        </div>
        {subData && !subData.payments_configured && (
          <p className="inline-notice">
            Stripe credentials (STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET) are not configured on this server. Paid upgrades require real Stripe billing configuration; Free tier remains active.
          </p>
        )}
        {error && <p className="inline-error">{error}</p>}
        {notice && <p className="auth-notice">{notice}</p>}
      </div>

      <div className="pricing-grid">
        {Object.entries(plans).map(([key, plan]) => {
          const isCurrent = subData?.current_plan === key
          return (
            <div className={`pricing-card ${isCurrent ? 'featured' : ''}`} key={key}>
              <h3>{plan.name}</h3>
              <div className="price-line">
                <strong>₹{plan.price_monthly_inr}</strong>
                <span>/month</span>
              </div>
              <ul>
                {(plan.features || []).map((f) => (
                  <li key={f}><Check size={14} /> {f}</li>
                ))}
              </ul>
              <button
                className={isCurrent ? 'btn-secondary full' : 'btn-primary full'}
                type="button"
                disabled={isCurrent}
                onClick={() => selectPlan(key)}
              >
                {isCurrent ? 'Current Plan' : `Select ${plan.name}`}
              </button>
            </div>
          )
        })}
      </div>
    </div>
  )
}

export function SettingsView({ user, onUserUpdated, theme, onToggleTheme }) {
  const [fullName, setFullName] = useState(user?.full_name || '')
  const [institution, setInstitution] = useState(user?.institution || '')
  const [researchField, setResearchField] = useState(user?.research_field || '')
  const [bio, setBio] = useState(user?.bio || '')
  const [sessions, setSessions] = useState([])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const loadSessions = useCallback(async () => {
    try {
      const data = await apiRequest('/auth/sessions')
      setSessions(data.sessions || [])
    } catch {
      // Ignore session-list failures in the profile view.
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadInitialSessions() {
      try {
        const data = await apiRequest('/auth/sessions')
        if (!cancelled) setSessions(data.sessions || [])
      } catch {
        // Ignore session-list failures in the profile view.
      }
    }
    void loadInitialSessions()
    return () => {
      cancelled = true
    }
  }, [])

  async function saveProfile(event) {
    event.preventDefault()
    setError('')
    setNotice('')
    try {
      const updated = await apiRequest('/auth/me', {
        method: 'PATCH',
        body: JSON.stringify({
          full_name: fullName,
          institution,
          research_field: researchField,
          bio,
          preferences: { theme },
        }),
      })
      onUserUpdated(updated)
      setNotice('Profile and preferences saved.')
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="overview-grid equal">
      <form className="panel padded auth-form" onSubmit={saveProfile}>
        <p className="eyebrow">Account &amp; Profile</p>
        <h3>Researcher Settings</h3>
        <label>
          Full Name
          <input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
        </label>
        <label>
          Institution
          <input value={institution} onChange={(e) => setInstitution(e.target.value)} />
        </label>
        <label>
          Research Field
          <input value={researchField} onChange={(e) => setResearchField(e.target.value)} />
        </label>
        <label>
          Academic Bio
          <textarea rows={3} value={bio} onChange={(e) => setBio(e.target.value)} />
        </label>
        <div className="row-actions">
          <button className="btn-secondary" type="button" onClick={onToggleTheme}>
            Theme: {theme === 'dark' ? 'Dark Navy' : 'Academic Light'}
          </button>
          <button className="btn-primary" type="submit">Save Changes</button>
        </div>
        {notice && <p className="auth-notice">{notice}</p>}
        {error && <p className="inline-error">{error}</p>}
      </form>

      <div className="panel padded">
        <p className="eyebrow">Security</p>
        <h3>Active Sessions ({sessions.length})</h3>
        <div className="list-body">
          {sessions.map((s) => (
            <div className="doc-row" key={s.id}>
              <div>
                <strong>{s.ip_address || 'Local session'}</strong>
                <small>{(s.user_agent || 'Browser client').slice(0, 60)}</small>
              </div>
              <button
                className="btn-ghost-xs danger"
                type="button"
                onClick={async () => {
                  await apiRequest(`/auth/sessions/${s.id}`, { method: 'DELETE' })
                  await loadSessions()
                }}
              >
                Revoke
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export function HelpSupportView() {
  return (
    <div className="page-stack">
      <div className="panel padded">
        <p className="eyebrow">Documentation &amp; Privacy</p>
        <h3>Help, Llama Setup &amp; Data Privacy</h3>
        <div className="kv-grid">
          <div className="kv-card">
            <span className="eyebrow">Llama AI Configuration</span>
            <p>
              Run Ollama locally (e.g. <code>ollama pull llama3.1:8b</code> and{' '}
              <code>ollama pull nomic-embed-text</code>) or use any OpenAI-compatible Llama API
              (vLLM, Groq, Together, Meta Llama API). Set <code>LLAMA_BASE_URL</code> (e.g.{' '}
              <code>http://localhost:11434/v1</code>), <code>LLAMA_MODEL=llama3.1:8b</code>, and
              optionally <code>LLAMA_API_KEY</code> in your root <code>.env</code> file, then restart
              the backend server. API keys are never exposed to the browser.
            </p>
          </div>
          <div className="kv-card">
            <span className="eyebrow">AI Data Disclosure</span>
            <p>
              <ShieldCheck size={14} /> When you ask a question about an uploaded PDF or run Summarization, Extraction, Comparison, Similarity, or Gap Detection, relevant document excerpts and metadata are sent from the ResearchAI backend to your configured Llama endpoint to generate your analysis.
            </p>
          </div>
          <div className="kv-card">
            <span className="eyebrow">Scholarly Sources</span>
            <p>
              Paper discovery integrates OpenAlex, Crossref, arXiv, PubMed, and Semantic Scholar using official APIs and returns verified DOIs and open-access links without bypassing publisher paywalls.
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
