import { describe, expect, it, vi, beforeEach } from 'vitest';
import { listProducts, createOrder, orderTotal, transitionOrder } from './api';

describe('orderTotal', () => {
  it('sums unit price times quantity', () => {
    expect(orderTotal([
      { unitPrice: 34.98, quantity: 2 },
      { unitPrice: 99.0, quantity: 1 },
    ])).toBeCloseTo(168.96, 2);
  });

  it('is zero for no lines', () => {
    expect(orderTotal([])).toBe(0);
  });
});

describe('api client', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn());
  });

  it('listProducts hits the catalog endpoint', async () => {
    fetch.mockResolvedValue({ ok: true, status: 200, json: async () => [] });
    await listProducts('Paint');
    expect(fetch).toHaveBeenCalledWith(
      '/api/products?department=Paint',
      expect.objectContaining({ headers: expect.anything() }),
    );
  });

  it('createOrder posts the order body', async () => {
    fetch.mockResolvedValue({
      ok: true, status: 201, json: async () => ({ id: 'ORD-1', status: 'PLACED' }),
    });
    const order = await createOrder('3505', 'Demo Customer',
      [{ sku: 'PNT-INT-1G', quantity: 2 }], 'key-1');
    expect(order.id).toBe('ORD-1');
    const [, options] = fetch.mock.calls[0];
    expect(options.method).toBe('POST');
    expect(JSON.parse(options.body).storeId).toBe('3505');
  });

  it('transitionOrder posts to the action endpoint', async () => {
    fetch.mockResolvedValue({
      ok: true, status: 200, json: async () => ({ status: 'READY_FOR_PICKUP' }),
    });
    const order = await transitionOrder('ORD-1', 'ready');
    expect(order.status).toBe('READY_FOR_PICKUP');
    expect(fetch.mock.calls[0][0]).toBe('/api/orders/ORD-1/ready');
  });

  it('surfaces the server error message on failure', async () => {
    fetch.mockResolvedValue({
      ok: false, status: 409,
      json: async () => ({ message: 'insufficient stock for SKU DRL-KIT-20V' }),
    });
    await expect(createOrder('3505', 'Demo Customer',
      [{ sku: 'DRL-KIT-20V', quantity: 999 }], 'key-2'))
      .rejects.toThrow('insufficient stock for SKU DRL-KIT-20V');
  });
});
