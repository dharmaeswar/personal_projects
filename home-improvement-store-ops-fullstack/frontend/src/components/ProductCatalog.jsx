export default function ProductCatalog({ products, onAdd }) {
  if (products.length === 0) return <p>No products found.</p>;
  return (
    <table>
      <thead>
        <tr><th>SKU</th><th>Product</th><th>Department</th><th>Price</th><th>Unit</th>{onAdd && <th>Cart</th>}</tr>
      </thead>
      <tbody>
        {products.map((p) => (
          <tr key={p.sku}>
            <td>{p.sku}</td>
            <td>{p.name}</td>
            <td>{p.department}</td>
            <td>${p.price.toFixed(2)}</td>
            <td>{p.unit}</td>
            {onAdd && (
              <td>
                <button type="button" aria-label={`Add ${p.name} to cart`}
                  onClick={() => onAdd(p)}>Add to cart</button>
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
