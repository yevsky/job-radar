import { useState, type FormEvent } from 'react'
import { Link, Navigate, NavLink, useLocation, useNavigate } from 'react-router-dom'

import { API_MODE } from '@/api/config'

import { useAuth } from './AuthContext'

/** What a signed-out visitor learns about the app, shown beside the form. */
const FEATURES = [
  {
    title: 'Search several sources at once',
    text: 'Closed offers and offers far from your level are filtered out.',
  },
  {
    title: 'AI summary and a 0–100 match score',
    text: 'Each offer is compared with your profile and your PDF CV.',
  },
  {
    title: 'A board from saved to accepted',
    text: 'Notes, interview dates and a calendar for every application.',
  },
  {
    title: 'An assistant that asks before it acts',
    text: 'Ask about your job search in plain language.',
  },
]

function Intro() {
  return (
    <section className="auth-intro">
      <div className="row" style={{ gap: 12 }}>
        <img src="/radar.svg" alt="" className="brand-mark" />
        <div className="brand-name">JobRadar</div>
      </div>
      <h1>Your job search, organised</h1>
      <p className="auth-lead">
        Search job sources, let AI read the postings and track every application on one board.
      </p>
      <ol className="auth-features">
        {FEATURES.map((f, i) => (
          <li key={f.title}>
            <span className="auth-num">{i + 1}</span>
            <div>
              <strong>{f.title}</strong>
              <p className="small muted">{f.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}

function AuthForm({ mode }: { mode: 'login' | 'register' }) {
  const { user, login, register } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string>()
  const [busy, setBusy] = useState(false)
  const from = (location.state as { from?: string } | null)?.from ?? '/'

  if (user) return <Navigate to={from} replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(undefined)
    try {
      if (mode === 'login') await login(email, password)
      else await register(email, password)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong')
    } finally {
      setBusy(false)
    }
  }

  const isLogin = mode === 'login'
  return (
    <main className="auth">
      <Intro />
      <form className="card stack" onSubmit={submit}>
        {/* keep the place the user came from when switching between the two forms */}
        <nav className="auth-switch" aria-label="Sign in or create an account">
          <NavLink to="/login" state={location.state} replace>
            Sign in
          </NavLink>
          <NavLink to="/register" state={location.state} replace>
            Create account
          </NavLink>
        </nav>
        <h2>{isLogin ? 'Welcome back' : 'Create your account'}</h2>
        {API_MODE === 'mock' && (
          <p className="notice">Demo mode: any email and password will work.</p>
        )}
        <label className="field">
          <span>Email</span>
          <input
            className="input"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            className="input"
            type="password"
            autoComplete={isLogin ? 'current-password' : 'new-password'}
            minLength={isLogin ? undefined : 8}
            maxLength={128}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {!isLogin && <span className="hint">At least 8 characters.</span>}
        </label>
        {error && (
          <p className="error-text" role="alert">
            {error}
          </p>
        )}
        <button className="btn btn-primary btn-block" disabled={busy}>
          {busy ? 'Please wait…' : isLogin ? 'Sign in' : 'Create account'}
        </button>
        <p className="small muted">
          {isLogin ? (
            <>
              New here? <Link to="/register">Create an account</Link>
            </>
          ) : (
            <>
              Already registered? <Link to="/login">Sign in</Link>
            </>
          )}
        </p>
      </form>
    </main>
  )
}

export const LoginPage = () => <AuthForm mode="login" />
export const RegisterPage = () => <AuthForm mode="register" />
