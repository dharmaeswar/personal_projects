import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import CheckoutForm from '../components/CheckoutForm'

describe('CheckoutForm', () => {
  beforeEach(() => { global.fetch = vi.fn() })

  it('blocks a non-positive amount before any request', async () => {
    const user = userEvent.setup()
    render(<CheckoutForm />)
    await user.type(screen.getByLabelText('Amount (USD)'), '0')
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.click(screen.getByRole('button', { name: 'Pay' }))
    expect(screen.getByRole('alert')).toHaveTextContent('greater than zero')
    expect(global.fetch).not.toHaveBeenCalled()
  })

  it('sends integer cents with an idempotency key and confirms', async () => {
    const user = userEvent.setup()
    global.fetch.mockResolvedValue({
      ok: true,
      json: async () => ({ id: 'pi_0001', status: 'succeeded', risk: { decision: 'allow', reasons: [] } }),
    })
    render(<CheckoutForm />)
    await user.type(screen.getByLabelText('Amount (USD)'), '25.50')
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.click(screen.getByRole('button', { name: 'Pay' }))
    expect(screen.getByRole('status')).toHaveTextContent('Payment confirmed')
    const body = JSON.parse(global.fetch.mock.calls[0][1].body)
    expect(body.amount_cents).toBe(2550)
    expect(global.fetch.mock.calls[0][1].headers['Idempotency-Key']).toBeTruthy()
  })

  it('surfaces a risk-review hold with its reason', async () => {
    const user = userEvent.setup()
    global.fetch.mockResolvedValue({
      ok: true,
      json: async () => ({ id: 'pi_0002', status: 'in_review', risk: { decision: 'review', reasons: ['large amount'] } }),
    })
    render(<CheckoutForm />)
    await user.type(screen.getByLabelText('Amount (USD)'), '6000')
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.click(screen.getByRole('button', { name: 'Pay' }))
    expect(screen.getByRole('status')).toHaveTextContent('held for risk review: large amount')
  })
})
