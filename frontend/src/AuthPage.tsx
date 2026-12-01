import { useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowRight, LoaderCircle } from 'lucide-react'
import { api, readableError } from './api'
import type { Account } from './api'
import { NeuralBrain } from './NeuralBrain'
import { Logo, PoweredBy } from './ui'

type Mode = 'signin' | 'signup'

/** Sign in or create an account (email and password). Shown instead of the app until a session exists. */
export function AuthPage({ onSignedIn }: { onSignedIn: (account: Account) => void }) {
  const [mode, setMode] = useState<Mode>('signin')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const signup = mode === 'signup'

  async function submit(event: FormEvent) {
    event.preventDefault()
    setPending(true)
    setError('')
    try {
      const account = await api<Account>(signup ? '/auth/signup' : '/auth/login', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password }),
      })
      onSignedIn(account)
    } catch (failure) {
      setError(readableError(failure))
      setPending(false)
    }
  }

  function switchTo(next: Mode) {
    setMode(next)
    setError('')
  }

  return (
    <div className="auth-page">
      <header className="topbar auth-topbar">
        <span className="brand"><Logo />FirstLaunch</span>
        <div className="topbar-status"><PoweredBy /></div>
      </header>
      <main className="auth-stage">
        <div className="auth-brain" aria-hidden="true"><NeuralBrain stage="idle" rings={5} /></div>
        <section className="auth-card" aria-labelledby="auth-title">
          <h1 id="auth-title">{signup ? 'Create your account' : 'Welcome back'}</h1>
          <p className="auth-lede">
            {signup ? 'Your research library, launch plans and MVP websites stay private to your account.'
              : 'Sign in to open your research library and run new agents.'}
          </p>
          <div className="auth-switch" role="tablist" aria-label="Account">
            <button type="button" role="tab" aria-selected={!signup} onClick={() => switchTo('signin')}>Sign in</button>
            <button type="button" role="tab" aria-selected={signup} onClick={() => switchTo('signup')}>Create account</button>
          </div>
          <form className="auth-form" onSubmit={submit}>
            <label htmlFor="auth-email">Email</label>
            <input id="auth-email" type="email" value={email} onChange={event => setEmail(event.target.value)}
              autoComplete="email" required maxLength={254} placeholder="you@example.com" />
            <label htmlFor="auth-password">Password</label>
            <input id="auth-password" type="password" value={password} onChange={event => setPassword(event.target.value)}
              autoComplete={signup ? 'new-password' : 'current-password'} required minLength={8} maxLength={128}
              aria-describedby={signup ? 'auth-password-hint' : undefined} />
            {signup && <p className="auth-hint" id="auth-password-hint">At least 8 characters.</p>}
            {error && <p className="auth-error" role="alert">{error}</p>}
            <button className="primary auth-submit" type="submit" disabled={pending}>
              {pending ? <><LoaderCircle className="spin" size={17} aria-hidden="true" />{signup ? 'Creating account…' : 'Signing in…'}</>
                : <>{signup ? 'Create account' : 'Sign in'}<ArrowRight size={17} aria-hidden="true" /></>}
            </button>
          </form>
        </section>
      </main>
    </div>
  )
}
