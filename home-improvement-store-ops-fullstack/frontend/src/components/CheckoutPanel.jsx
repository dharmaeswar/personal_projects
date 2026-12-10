import { useState } from 'react';
import {
  cartItemCount, cartSubtotal, formatMoney, validateCheckout,
} from '../lib/cart';

/**
 * Accessible, responsive cart + checkout panel for the purchase flow.
 * Reusable: all state lives in the parent; this component renders the cart,
 * collects the pickup name, validates, and calls onCheckout({customerName}).
 * The parent performs the async REST call and surfaces server errors.
 */
export default function CheckoutPanel({
  cart, inventoryRows = [], onSetQuantity, onRemove, onCheckout,
  submitting = false, serverError = '',
}) {
  const [customerName, setCustomerName] = useState('');
  const [errors, setErrors] = useState([]);
  const subtotal = cartSubtotal(cart);
  const count = cartItemCount(cart);

  function handleSubmit(event) {
    event.preventDefault();
    const found = validateCheckout({ cart, customerName, inventoryRows });
    setErrors(found);
    if (found.length === 0) onCheckout({ customerName: customerName.trim() });
  }

  return (
    <form className="checkout" onSubmit={handleSubmit} noValidate>
      <p aria-live="polite">
        {count === 0
          ? 'Your cart is empty.'
          : `${count} item${count === 1 ? '' : 's'} in cart — subtotal ${formatMoney(subtotal)}`}
      </p>

      {cart.length > 0 && (
        <ul className="cart-lines">
          {cart.map((line) => (
            <li key={line.sku} className="cart-line">
              <span className="cart-line-name">{line.name}</span>
              <span>{formatMoney(line.unitPrice)} each</span>
              <span className="qty-controls">
                <button type="button" aria-label={`Decrease quantity of ${line.name}`}
                  onClick={() => onSetQuantity(line.sku, line.quantity - 1)}>−</button>
                <span aria-label={`Quantity of ${line.name}`}>{line.quantity}</span>
                <button type="button" aria-label={`Increase quantity of ${line.name}`}
                  onClick={() => onSetQuantity(line.sku, line.quantity + 1)}>+</button>
              </span>
              <span>{formatMoney(line.unitPrice * line.quantity)}</span>
              <button type="button" aria-label={`Remove ${line.name} from cart`}
                onClick={() => onRemove(line.sku)}>Remove</button>
            </li>
          ))}
        </ul>
      )}

      <label htmlFor="checkout-name">
        Name for pickup
        <input id="checkout-name" name="customerName" autoComplete="name"
          value={customerName} onChange={(e) => setCustomerName(e.target.value)} />
      </label>

      {(errors.length > 0 || serverError) && (
        <div role="alert" className="error">
          {errors.map((error) => <p key={error}>{error}</p>)}
          {serverError && <p>{serverError}</p>}
        </div>
      )}

      <p className="checkout-total">
        Subtotal (server confirms the final total): <strong>{formatMoney(subtotal)}</strong>
      </p>
      <button type="submit" disabled={submitting || cart.length === 0}>
        {submitting ? 'Placing order…' : 'Checkout for pickup'}
      </button>
    </form>
  );
}
