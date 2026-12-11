import { useState } from 'react'
import { apiPostWithRetry } from '../lib/api'

/**
 * Merchant checkout form (Dec 11, 2026, Stripe Payments & Risk update):
 * amount is entered in dollars, converted to integer cents client-side,
 * validated before any request, and submitted with one idempotency key
 * via apiPostWithRetry so a double-click or retry never charges twice.
 * The server risk decision (allow / review / deny) is surfaced plainly:
 * a payment held for review or blocked says so, with the reason.
 */
export default function CheckoutForm({ merchantId = 'demo-merchant', onComplete }) {
  const [amount, setAmount] = useState('')
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [status, setStatus] = useState('idle')

  async function submit(event) {
    event.preventDefault()
    setError('')
    const dollars = Number(amount)
    if (!amount.trim() || Number.isNaN(dollars) || dollars <= 0) {
      setError('Enter an amount greater than zero.')
      return
    }
    if (!email.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    setStatus('sending')
    try {
      const intent = await apiPostWithRetry('/api/checkout/intents', {
        amount_cents: Math.round(dollars * 100),
        currency: 'USD',
        merchant_id: merchantId,
        customer_email: email.trim(),
      })
      setResult(intent)
      setStatus('done')
      onComplete?.(intent)
    } catch (err) {
      setStatus('idle')
      setError(err.data?.fields ? `Check these fields: ${err.data.fields.join(', ')}` : err.message)
    }
  }

  if (result) {
    const risk = result.risk || {}
    if (result.status === 'in_review') {
      return <p role="status">Payment received and held for risk review: {(risk.reasons || []).join(', ')}.</p>
    }
    if (result.status === 'blocked') {
      return <p role="alert">Payment blocked by risk checks: {(risk.reasons || []).join(', ')}.</p>
    }
    return <p role="status">Payment confirmed. Receipt {result.id}.</p>
  }
  return (
    <form onSubmit={submit} aria-label="Checkout form">
      <label>
        Amount (USD)
        <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
      </label>
      <label>
        Email
        <input type="text" inputMode="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      {error && <p role="alert">{error}</p>}
      <button type="submit" disabled={status === 'sending'}>
        {status === 'sending' ? 'Processing…' : 'Pay'}
      </button>
    </form>
  )
}
