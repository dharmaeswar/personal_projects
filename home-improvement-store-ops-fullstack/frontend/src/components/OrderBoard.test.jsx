import { render, screen, fireEvent } from '@testing-library/react';
import { vi } from 'vitest';
import OrderBoard from './OrderBoard';

const ORDERS = [
  {
    id: 'ORD-AAA', storeId: '3505', customerName: 'Demo Customer',
    lines: [{ sku: 'PNT-INT-1G', quantity: 2, unitPrice: 34.98 }],
    total: 69.96, status: 'PLACED',
  },
  {
    id: 'ORD-BBB', storeId: '3505', customerName: 'Second Customer',
    lines: [{ sku: 'DRL-KIT-20V', quantity: 1, unitPrice: 99.0 }],
    total: 99.0, status: 'READY_FOR_PICKUP',
  },
];

test('shows per-status actions', () => {
  const onAction = vi.fn();
  render(<OrderBoard orders={ORDERS} onAction={onAction} />);
  expect(screen.getByText('ORD-AAA')).toBeInTheDocument();
  expect(screen.getByText('$69.96')).toBeInTheDocument();
  fireEvent.click(screen.getAllByText('Mark ready')[0]);
  expect(onAction).toHaveBeenCalledWith('ORD-AAA', 'ready');
  fireEvent.click(screen.getByText('Mark picked up'));
  expect(onAction).toHaveBeenCalledWith('ORD-BBB', 'pickup');
});

test('shows an empty message with no orders', () => {
  render(<OrderBoard orders={[]} onAction={() => {}} />);
  expect(screen.getByText('No pickup orders yet.')).toBeInTheDocument();
});
