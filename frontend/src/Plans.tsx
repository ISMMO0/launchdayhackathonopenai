import { useState } from 'react'
import { CheckCircle2 } from 'lucide-react'
import type { Config } from './api'
import { BillingOffers, CHECKOUT_KEY } from './BillingOffers'

/** Read once: set just before redirecting to Mollie, so a visit back from checkout can say so. */
function takeReturningPlan() {
  try {
    const plan = sessionStorage.getItem(CHECKOUT_KEY)
    sessionStorage.removeItem(CHECKOUT_KEY)
    return plan
  } catch {
    return null
  }
}

export function Plans({ config }: { config: Config | null }) {
  const [returning] = useState(takeReturningPlan)
  return (
    <section className="plans-page" aria-labelledby="plans-title">
      <header className="plans-head">
        <h1 id="plans-title">Plans</h1>
        <p>Your first complete project is free. Choose a monthly plan to research more markets and build more MVP websites.</p>
      </header>
      {returning && (
        <p className="plans-return" role="status"><CheckCircle2 size={18} aria-hidden="true" />
          Welcome back from Mollie checkout for {returning}. Your subscription starts once Mollie confirms the payment.</p>
      )}
      {config && !config.billing_configured && (
        <p className="plans-return plans-off" role="status">Checkout is not set up on this server yet. Add the Mollie settings to enable it.</p>
      )}
      {config ? <BillingOffers plans={config.billing_plans} intro={false} configured={config.billing_configured} />
        : <p className="library-state">Loading plans…</p>}
    </section>
  )
}
