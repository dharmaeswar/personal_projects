/** Thin fetch wrapper over the store-ops REST API. */

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers ?? {}) },
    ...options,
  });
  if (!response.ok) {
    let detail = `Request failed: ${response.status}`;
    try {
      const body = await response.json();
      if (body.message) detail = body.message;
    } catch {
      // Keep the status-based message when the error body is not JSON.
    }
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
}

export function listProducts(department) {
  const query = department ? `?department=${encodeURIComponent(department)}` : '';
  return request(`/api/products${query}`);
}

export function getInventory(storeId) {
  return request(`/api/stores/${encodeURIComponent(storeId)}/inventory`);
}

export function adjustInventory(storeId, sku, type, quantity) {
  return request(`/api/stores/${encodeURIComponent(storeId)}/inventory/adjust`, {
    method: 'POST',
    body: JSON.stringify({ sku, type, quantity }),
  });
}

export function createOrder(storeId, customerName, lines, idempotencyKey) {
  return request('/api/orders', {
    method: 'POST',
    body: JSON.stringify({ storeId, customerName, lines, idempotencyKey }),
  });
}

export function listOrders(storeId, status) {
  const params = new URLSearchParams();
  if (storeId) params.set('storeId', storeId);
  if (status) params.set('status', status);
  const query = params.toString();
  return request(query ? `/api/orders?${query}` : '/api/orders');
}

export function transitionOrder(id, action) {
  return request(`/api/orders/${encodeURIComponent(id)}/${action}`, { method: 'POST' });
}

export function listEvents(type) {
  const query = type ? `?type=${encodeURIComponent(type)}` : '';
  return request(`/api/events${query}`);
}

/** Client-side order total from priced lines; the server total governs. */
export function orderTotal(lines) {
  return lines.reduce((sum, line) => sum + line.unitPrice * line.quantity, 0);
}
