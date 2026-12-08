export default function OrderBoard({ orders, onAction }) {
  if (orders.length === 0) return <p>No pickup orders yet.</p>;
  return (
    <table>
      <thead>
        <tr><th>Order</th><th>Store</th><th>Customer</th><th>Lines</th><th>Total</th><th>Status</th><th>Actions</th></tr>
      </thead>
      <tbody>
        {orders.map((order) => (
          <tr key={order.id}>
            <td>{order.id}</td>
            <td>{order.storeId}</td>
            <td>{order.customerName}</td>
            <td>{order.lines.map((l) => `${l.sku} x${l.quantity}`).join(', ')}</td>
            <td>${order.total.toFixed(2)}</td>
            <td>{order.status}</td>
            <td>
              {order.status === 'PLACED' && (
                <>
                  <button type="button" onClick={() => onAction(order.id, 'ready')}>Mark ready</button>
                  <button type="button" onClick={() => onAction(order.id, 'cancel')}>Cancel</button>
                </>
              )}
              {order.status === 'READY_FOR_PICKUP' && (
                <>
                  <button type="button" onClick={() => onAction(order.id, 'pickup')}>Mark picked up</button>
                  <button type="button" onClick={() => onAction(order.id, 'cancel')}>Cancel</button>
                </>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
