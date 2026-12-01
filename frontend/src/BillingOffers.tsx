import { useState } from 'react'
import { ArrowRight, Check, CreditCard } from 'lucide-react'
import { api, readableError } from './api'
import { LiquidMetalHover } from './LiquidMetal'
import type { BillingPlan } from './api'

export const CHECKOUT_KEY = 'fieldwork.checkoutPlan'

export function BillingOffers({ plans, intro = true, configured = true }: { plans: BillingPlan[]; intro?: boolean; configured?: boolean }) {
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')

  async function checkout(plan: BillingPlan) {
    setError('')
    setPending(plan.id)
    try {
      const result = await api<{ checkout_url: string }>('/billing/checkout', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plan_id: plan.id }),
      })
      try { sessionStorage.setItem(CHECKOUT_KEY, plan.name) } catch { /* The return note is optional. */ }
      window.location.assign(result.checkout_url)
    } catch (failure) {
      setError(readableError(failure))
      setPending('')
    }
  }

  return (
    <section className="billing-section" aria-labelledby="billing-title">
      {intro && <div className="billing-intro">
        <span className="billing-eyebrow">Continue building</span>
        <h2 id="billing-title">Choose a monthly plan</h2>
        <p>Your first complete project is free. Pick a plan for your next projects.</p>
      </div>}

      <div className="billing-plans">
        {plans.map(plan => (
          <LiquidMetalHover key={plan.id}><article className="billing-plan">
            <div className="billing-plan-heading">
              <span className="billing-plan-icon"><CreditCard size={17} aria-hidden="true" /></span>
              <h3>{plan.name}</h3>
            </div>
            <p className="billing-price">€{Number(plan.amount).toFixed(0)}<span> / month</span></p>
            <p className="billing-description">{plan.description}</p>
            <p className="billing-project-limit"><Check size={15} aria-hidden="true" />
              {plan.active_projects_limit === null
                ? 'No hard project-count limit'
                : `${plan.active_projects_limit} active projects at a time`}
            </p>
            <ul className="billing-features">
              {plan.features.map(feature => <li key={feature}>{feature}</li>)}
            </ul>
            <button className="primary billing-action" type="button"
              disabled={!configured || Boolean(pending)}
              onClick={() => void checkout(plan)}>
              {pending === plan.id ? 'Opening checkout…' : 'Choose ' + plan.name}
              <ArrowRight size={17} aria-hidden="true" />
            </button>
          </article></LiquidMetalHover>
        ))}
      </div>

      {error && <p className="banner-error" role="alert">{error}</p>}
      <p className="billing-note">Checkout uses your account email.</p>
      <p className="billing-note">The first monthly payment is due at checkout. The recurring plan starts the following month.</p>
      <p className="billing-note billing-cost-note">Pro has no fixed project-count cap. Every research run and landing-page build still uses external research and generation resources.</p>
      <p className="billing-powered">Powered by <strong>Mollie</strong></p>
    </section>
  )
}
