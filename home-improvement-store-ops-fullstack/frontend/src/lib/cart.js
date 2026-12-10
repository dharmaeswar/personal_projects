/**
 * Pure cart / checkout state helpers for the purchase (checkout) flow.
 *
 * A cart line is { sku, name, unitPrice, quantity }. All helpers return new
 * arrays (no mutation) so React state updates stay predictable. Money is
 * summed in integer cents to avoid float drift; the server total returned
 * by POST /api/orders still governs at checkout.
 */

export function addItem(cart, product, quantity = 1) {
  const qty = Math.max(1, Math.floor(quantity) || 1);
  const existing = cart.find((line) => line.sku === product.sku);
  if (existing) {
    return cart.map((line) =>
      line.sku === product.sku ? { ...line, quantity: line.quantity + qty } : line);
  }
  return [...cart, {
    sku: product.sku, name: product.name, unitPrice: product.price, quantity: qty,
  }];
}

export function setQuantity(cart, sku, quantity) {
  const qty = Math.floor(quantity);
  if (!Number.isFinite(qty) || qty < 1) {
    return cart.filter((line) => line.sku !== sku);
  }
  return cart.map((line) => (line.sku === sku ? { ...line, quantity: qty } : line));
}

export function removeItem(cart, sku) {
  return cart.filter((line) => line.sku !== sku);
}

export function cartItemCount(cart) {
  return cart.reduce((sum, line) => sum + line.quantity, 0);
}

export function cartSubtotalCents(cart) {
  return cart.reduce(
    (sum, line) => sum + Math.round(line.unitPrice * 100) * line.quantity, 0);
}

export function cartSubtotal(cart) {
  return cartSubtotalCents(cart) / 100;
}

export function formatMoney(amount) {
  return `$${amount.toFixed(2)}`;
}

/**
 * Validate a checkout attempt before the async REST call.
 * inventoryRows: [{ sku, available }] for the pickup store (may be empty,
 * in which case stock is left for the server to check).
 * Returns a list of plain-language error strings; empty means valid.
 */
export function validateCheckout({ cart, customerName, inventoryRows = [] }) {
  const errors = [];
  if (!customerName || !customerName.trim()) {
    errors.push('Enter a name for pickup.');
  }
  if (!cart || cart.length === 0) {
    errors.push('Your cart is empty. Add at least one item before checkout.');
    return errors;
  }
  const availableBySku = new Map(inventoryRows.map((row) => [row.sku, row.available]));
  for (const line of cart) {
    if (line.quantity < 1) {
      errors.push(`Quantity for ${line.name} must be at least 1.`);
    }
    const available = availableBySku.get(line.sku);
    if (available !== undefined && line.quantity > available) {
      errors.push(
        `Only ${available} of ${line.name} available for pickup at this store.`);
    }
  }
  return errors;
}

/** Shape the cart into the order lines the REST API expects. */
export function toOrderLines(cart) {
  return cart.map((line) => ({ sku: line.sku, quantity: line.quantity }));
}
