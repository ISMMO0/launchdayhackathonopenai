import { useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowRight, CreditCard } from 'lucide-react'
import { api, readableError } from './api'
import type { BillingPlan } from './api'

export function BillingOffers({ plans }: { plans: BillingPlan[] }) {
  const [email, setEmail] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')

  async function checkout(event: FormEvent<HTMLFormElement>, plan: BillingPlan) {
    event.preventDefault()
    setError('')
    setPending(plan.id)
    try {
      const result = await api<{ checkout_url: string }>('/billing/checkout', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, plan_id: plan.id }),
      })
      window.location.assign(result.checkout_url)
    } catch (failure) {
      setError(readableError(failure))
      setPending('')
    }
  }

  return (
    <section className="card billing-card" aria-labelledby="billing-title">
      <div className="card-heading">
        <div className="icon-box"><CreditCard size={20} aria-hidden="true" /></div>
        <div><h2 id="billing-title">Continue with a monthly plan</h2>
          <p>Your first full project is free. Choose a plan for your next projects.</p></div>
      </div>
      <div className="billing-plans">
        {plans.map(plan => (
          <form className="billing-plan" key={plan.id} onSubmit={event => void checkout(event, plan)}>
            <h3>{plan.name}</h3>
            <p className="billing-price">€{Number(plan.amount).toFixed(0)}<span>/month</span></p>
            <p>{plan.projects_per_month} complete projects per month</p>
            <label className="billing-email-label" htmlFor={'billing-email-' + plan.id}>Email for Mollie checkout</label>
            <input id={'billing-email-' + plan.id} type="email" value={email} onChange={event => setEmail(event.target.value)}
              autoComplete="email" required maxLength={254} placeholder="you@example.com" />
            <button className="primary" disabled={Boolean(pending)}>
              {pending === plan.id ? 'Opening checkout…' : 'Subscribe'}<ArrowRight size={17} aria-hidden="true" />
            </button>
          </form>
        ))}
      </div>
      {error && <p className="inline-error" role="alert">{error}</p>}
      <p className="billing-note">The first monthly payment is charged at checkout. Your recurring plan starts the following month.</p>
    </section>
  )
}
