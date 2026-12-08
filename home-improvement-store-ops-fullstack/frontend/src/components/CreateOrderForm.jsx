import { useState } from 'react';

export default function CreateOrderForm({ products, storeId, onSubmit, submitting }) {
  const [customerName, setCustomerName] = useState('');
  const [sku, setSku] = useState(products[0]?.sku ?? '');
  const [quantity, setQuantity] = useState(1);

  function handleSubmit(event) {
    event.preventDefault();
    if (!customerName.trim() || !sku) return;
    onSubmit({ customerName: customerName.trim(), lines: [{ sku, quantity }] });
  }

  return (
    <form onSubmit={handleSubmit}>
      <label>
        Customer name
        <input value={customerName} onChange={(e) => setCustomerName(e.target.value)} required />
      </label>
      <label>
        Product
        <select value={sku} onChange={(e) => setSku(e.target.value)}>
          {products.map((p) => (
            <option key={p.sku} value={p.sku}>{p.name} — ${p.price.toFixed(2)}</option>
          ))}
        </select>
      </label>
      <label>
        Quantity
        <input type="number" min="1" value={quantity}
          onChange={(e) => setQuantity(Math.max(1, Number(e.target.value) || 1))} />
      </label>
      <button type="submit" disabled={submitting || products.length === 0}>
        {submitting ? 'Placing…' : `Place pickup order at store ${storeId}`}
      </button>
    </form>
  );
}
