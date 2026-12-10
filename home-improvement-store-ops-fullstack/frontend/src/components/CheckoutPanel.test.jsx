import { fireEvent, render, screen } from '@testing-library/react';
import { vi } from 'vitest';
import CheckoutPanel from './CheckoutPanel';
import { addItem } from '../lib/cart';

const PAINT = { sku: 'PNT-INT-1G', name: 'Interior Latex Paint, 1 gal', price: 34.98 };

function renderPanel(overrides = {}) {
  const props = {
    cart: addItem([], PAINT, 2),
    inventoryRows: [{ sku: PAINT.sku, available: 10 }],
    onSetQuantity: vi.fn(),
    onRemove: vi.fn(),
    onCheckout: vi.fn(),
    ...overrides,
  };
  render(<CheckoutPanel {...props} />);
  return props;
}

test('renders cart lines, accessible quantity controls and subtotal', () => {
  renderPanel();
  expect(screen.getByText(/2 items in cart/)).toBeInTheDocument();
  expect(screen.getAllByText('$69.96').length).toBeGreaterThan(0);
  expect(screen.getByRole('button', {
    name: 'Increase quantity of Interior Latex Paint, 1 gal',
  })).toBeInTheDocument();
  expect(screen.getByLabelText(/Name for pickup/)).toBeInTheDocument();
});

test('quantity and remove buttons call back with the SKU', () => {
  const props = renderPanel();
  fireEvent.click(screen.getByRole('button', {
    name: 'Increase quantity of Interior Latex Paint, 1 gal',
  }));
  expect(props.onSetQuantity).toHaveBeenCalledWith(PAINT.sku, 3);
  fireEvent.click(screen.getByRole('button', {
    name: 'Remove Interior Latex Paint, 1 gal from cart',
  }));
  expect(props.onRemove).toHaveBeenCalledWith(PAINT.sku);
});

test('checkout without a pickup name shows an alert and does not submit', () => {
  const props = renderPanel();
  fireEvent.click(screen.getByRole('button', { name: 'Checkout for pickup' }));
  expect(screen.getByRole('alert')).toHaveTextContent('Enter a name for pickup.');
  expect(props.onCheckout).not.toHaveBeenCalled();
});

test('valid checkout submits the trimmed pickup name', () => {
  const props = renderPanel();
  fireEvent.change(screen.getByLabelText(/Name for pickup/),
    { target: { value: '  Demo Customer  ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Checkout for pickup' }));
  expect(props.onCheckout).toHaveBeenCalledWith({ customerName: 'Demo Customer' });
});

test('empty cart disables checkout and says so', () => {
  renderPanel({ cart: [] });
  expect(screen.getByText('Your cart is empty.')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Checkout for pickup' })).toBeDisabled();
});
