import { useState } from 'react'
import { X } from 'lucide-react'
import { apiRequest, storeTokens } from '../api/client'
import BrandLogo from './BrandLogo'

export default function AuthModal({ mode, onChangeMode, onClose, onAuthSuccess }) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [devToken, setDevToken] = useState('')

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setNotice('')
    const form = new FormData(event.currentTarget)
    setLoading(true)

    try {
      if (mode === 'register') {
        const password = String(form.get('password') || '')
        const confirmPassword = String(form.get('confirm_password') || '')
        if (password !== confirmPassword) {
          setError('Passwords do not match.')
          setLoading(false)
          return
        }
        const data = await apiRequest('/auth/register', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({
            full_name: String(form.get('full_name') || '').trim(),
            email: String(form.get('email') || '').trim(),
            password,
            confirm_password: confirmPassword,
            institution: String(form.get('institution') || '').trim() || null,
            research_field: String(form.get('research_field') || '').trim() || null,
            terms_accepted: form.get('terms_accepted') === 'on',
          }),
        })
        storeTokens(data.access_token, data.refresh_token)
        onAuthSuccess(data.user, data.dev_verification_token)
        return
      }

      if (mode === 'signin') {
        const data = await apiRequest('/auth/login', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({
            email: String(form.get('email') || '').trim(),
            password: String(form.get('password') || ''),
            remember_me: form.get('remember_me') === 'on',
          }),
        })
        storeTokens(data.access_token, data.refresh_token)
        onAuthSuccess(data.user)
        return
      }

      if (mode === 'forgot') {
        const data = await apiRequest('/auth/forgot-password', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({ email: String(form.get('email') || '').trim() }),
        })
        setNotice(data.message)
        if (data.dev_token) setDevToken(data.dev_token)
        return
      }

      if (mode === 'reset') {
        const data = await apiRequest('/auth/reset-password', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({
            token: String(form.get('token') || '').trim(),
            new_password: String(form.get('new_password') || ''),
            confirm_password: String(form.get('confirm_password') || ''),
          }),
        })
        setNotice(data.message)
        onChangeMode('signin')
        return
      }

      if (mode === 'verify') {
        const data = await apiRequest('/auth/verify-email', {
          method: 'POST',
          skipAuth: true,
          body: JSON.stringify({ token: String(form.get('token') || '').trim() }),
        })
        setNotice(data.message)
      }
    } catch (err) {
      setError(err.message || 'Authentication request failed.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="auth-title">
        <button className="modal-close" type="button" aria-label="Close" onClick={onClose}>
          <X size={16} />
        </button>

        <div className="auth-logo-row">
          <BrandLogo size="md" showText />
        </div>
        <p className="eyebrow">
          {mode === 'register'
            ? 'Create Workspace'
            : mode === 'forgot'
              ? 'Account Recovery'
              : mode === 'reset'
                ? 'Reset Password'
                : mode === 'verify'
                  ? 'Verify Email'
                  : 'Welcome Back'}
        </p>
        <h2 id="auth-title">
          {mode === 'register'
            ? 'Create your ResearchAI account'
            : mode === 'forgot'
              ? 'Request password reset'
              : mode === 'reset'
                ? 'Set a new password'
                : mode === 'verify'
                  ? 'Verify your email address'
                  : 'Sign in to ResearchAI'}
        </h2>

        <form className="auth-form" onSubmit={handleSubmit}>
          {mode === 'register' && (
            <>
              <label>
                Full name
                <input name="full_name" type="text" placeholder="Dr. Ada Lovelace" required minLength={2} />
              </label>
              <div className="auth-row-2">
                <label>
                  Institution
                  <input name="institution" type="text" placeholder="University / Lab" />
                </label>
                <label>
                  Research field
                  <input name="research_field" type="text" placeholder="Machine Learning" />
                </label>
              </div>
            </>
          )}

          {(mode === 'signin' || mode === 'register' || mode === 'forgot') && (
            <label>
              Email address
              <input name="email" type="email" placeholder="researcher@university.edu" required />
            </label>
          )}

          {(mode === 'signin' || mode === 'register') && (
            <label>
              Password
              <input
                name="password"
                type="password"
                placeholder="Minimum 8 characters"
                minLength={mode === 'register' ? 8 : 1}
                required
              />
            </label>
          )}

          {mode === 'register' && (
            <>
              <label>
                Confirm password
                <input name="confirm_password" type="password" placeholder="Repeat password" minLength={8} required />
              </label>
              <label className="checkbox-row">
                <input name="terms_accepted" type="checkbox" required />
                <span>I accept the Terms of Service and privacy notice for AI document processing.</span>
              </label>
            </>
          )}

          {mode === 'signin' && (
            <div className="auth-inline-links">
              <label className="checkbox-row">
                <input name="remember_me" type="checkbox" />
                <span>Remember me</span>
              </label>
              <button type="button" className="text-link" onClick={() => onChangeMode('forgot')}>
                Forgot password?
              </button>
            </div>
          )}

          {(mode === 'reset' || mode === 'verify') && (
            <label>
              Verification / Reset Token
              <input name="token" type="text" defaultValue={devToken} placeholder="Paste token" required />
            </label>
          )}

          {mode === 'reset' && (
            <>
              <label>
                New password
                <input name="new_password" type="password" minLength={8} required />
              </label>
              <label>
                Confirm new password
                <input name="confirm_password" type="password" minLength={8} required />
              </label>
            </>
          )}

          {error && <p className="auth-error">{error}</p>}
          {notice && <p className="auth-notice">{notice}</p>}
          {devToken && (
            <div className="dev-token-box">
              <small>Development reset token: <code>{devToken}</code></small>
              <button type="button" className="text-link" onClick={() => onChangeMode('reset')}>
                Use token to reset password →
              </button>
            </div>
          )}

          <button className="auth-submit" type="submit" disabled={loading}>
            {loading
              ? 'Processing...'
              : mode === 'register'
                ? 'Create account'
                : mode === 'forgot'
                  ? 'Send reset token'
                  : mode === 'reset'
                    ? 'Update password'
                    : mode === 'verify'
                      ? 'Verify email'
                      : 'Sign in'}
          </button>
        </form>

        <div className="auth-switch">
          {mode === 'register' ? (
            <>
              Already have an account?{' '}
              <button type="button" onClick={() => onChangeMode('signin')}>Sign in</button>
            </>
          ) : mode === 'signin' ? (
            <>
              New to ResearchAI?{' '}
              <button type="button" onClick={() => onChangeMode('register')}>Create account</button>
            </>
          ) : (
            <button type="button" onClick={() => onChangeMode('signin')}>Back to sign in</button>
          )}
        </div>
      </div>
    </div>
  )
}
