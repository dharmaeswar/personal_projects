export default function InventoryPanel({ rows, storeId }) {
  if (rows.length === 0) return <p>No inventory rows for store {storeId}.</p>;
  return (
    <table>
      <thead>
        <tr><th>SKU</th><th>On hand</th><th>Reserved</th><th>Available</th></tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.sku}>
            <td>{row.sku}</td>
            <td>{row.onHand}</td>
            <td>{row.reserved}</td>
            <td>{row.onHand - row.reserved}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
