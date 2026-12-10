import { describe, expect, it } from 'vitest';
import {
  addItem, cartItemCount, cartSubtotal, removeItem, setQuantity,
  toOrderLines, validateCheckout,
} from './cart';

const PAINT = { sku: 'PNT-INT-1G', name: 'Interior Latex Paint, 1 gal', price: 34.98 };
const DRILL = { sku: 'DRL-KIT-20V', name: '20V Cordless Drill Kit', price: 99.0 };

describe('cart state', () => {
  it('adds a new line and merges repeat adds of the same SKU', () => {
    const cart = addItem(addItem([], PAINT), PAINT, 2);
    expect(cart).toHaveLength(1);
    expect(cart[0].quantity).toBe(3);
  });

  it('does not mutate the input cart', () => {
    const before = addItem([], PAINT);
    addItem(before, DRILL);
    expect(before).toHaveLength(1);
  });

  it('setQuantity updates, and quantity below 1 removes the line', () => {
    let cart = addItem([], PAINT, 2);
    cart = setQuantity(cart, PAINT.sku, 5);
    expect(cart[0].quantity).toBe(5);
    expect(setQuantity(cart, PAINT.sku, 0)).toEqual([]);
  });

  it('removeItem drops only the named SKU', () => {
    const cart = removeItem(addItem(addItem([], PAINT), DRILL), PAINT.sku);
    expect(cart.map((line) => line.sku)).toEqual([DRILL.sku]);
  });

  it('subtotal is cent-exact and count sums quantities', () => {
    const cart = addItem(addItem([], PAINT, 2), DRILL);
    expect(cartSubtotal(cart)).toBe(168.96);
    expect(cartItemCount(cart)).toBe(3);
    expect(cartSubtotal([])).toBe(0);
  });

  it('toOrderLines shapes lines for the REST API', () => {
    expect(toOrderLines(addItem([], PAINT, 2)))
      .toEqual([{ sku: 'PNT-INT-1G', quantity: 2 }]);
  });
});

describe('validateCheckout', () => {
  it('requires a pickup name and a non-empty cart', () => {
    expect(validateCheckout({ cart: [], customerName: '' })).toEqual([
      'Enter a name for pickup.',
      'Your cart is empty. Add at least one item before checkout.',
    ]);
  });

  it('flags quantities above available pickup stock', () => {
    const errors = validateCheckout({
      cart: addItem([], DRILL, 3),
      customerName: 'Demo Customer',
      inventoryRows: [{ sku: DRILL.sku, available: 2 }],
    });
    expect(errors).toEqual([
      'Only 2 of 20V Cordless Drill Kit available for pickup at this store.',
    ]);
  });

  it('passes a valid cart within stock', () => {
    expect(validateCheckout({
      cart: addItem([], PAINT, 2),
      customerName: 'Demo Customer',
      inventoryRows: [{ sku: PAINT.sku, available: 10 }],
    })).toEqual([]);
  });
});
