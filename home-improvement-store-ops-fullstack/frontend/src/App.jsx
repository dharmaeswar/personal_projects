import { useCallback, useEffect, useState } from 'react';
import ProductCatalog from './components/ProductCatalog';
import InventoryPanel from './components/InventoryPanel';
import OrderBoard from './components/OrderBoard';
import CreateOrderForm from './components/CreateOrderForm';
import { listProducts, getInventory, listOrders, createOrder, transitionOrder } from './lib/api';

const STORE_ID = '3505';

export default function App() {
  const [products, setProducts] = useState([]);
  const [inventory, setInventory] = useState([]);
  const [orders, setOrders] = useState([]);
  const [department, setDepartment] = useState('');
  const [loadError, setLoadError] = useState('');
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [productData, inventoryData, orderData] = await Promise.all([
        listProducts(department || undefined),
        getInventory(STORE_ID),
        listOrders(STORE_ID),
      ]);
      setProducts(productData);
      setInventory(inventoryData);
      setOrders(orderData);
      setLoadError('');
    } catch (err) {
      setLoadError(err.message);
    }
  }, [department]);

  useEffect(() => { refresh(); }, [refresh]);

  async function handleCreateOrder({ customerName, lines }) {
    setSubmitting(true);
    setFormError('');
    try {
      await createOrder(STORE_ID, customerName, lines, `web-${Date.now()}`);
      await refresh();
    } catch (err) {
      setFormError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleAction(id, action) {
    setFormError('');
    try {
      await transitionOrder(id, action);
      await refresh();
    } catch (err) {
      setFormError(err.message);
    }
  }

  const departments = [...new Set(products.map((p) => p.department))];

  return (
    <main>
      <h1>Store Ops — Buy Online, Pickup In Store</h1>
      <p>Store {STORE_ID} (Charlotte). Demo data only — no real store, order, or customer.</p>
      {loadError && <p className="error">Could not load store data: {loadError}</p>}
      {formError && <p className="error">{formError}</p>}

      <section>
        <h2>Product catalog</h2>
        <label>
          Department
          <select value={department} onChange={(e) => setDepartment(e.target.value)}>
            <option value="">All departments</option>
            {departments.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        <ProductCatalog products={products} />
      </section>

      <section>
        <h2>Store {STORE_ID} inventory</h2>
        <InventoryPanel rows={inventory} storeId={STORE_ID} />
      </section>

      <section>
        <h2>New pickup order</h2>
        <CreateOrderForm products={products} storeId={STORE_ID}
          onSubmit={handleCreateOrder} submitting={submitting} />
      </section>

      <section>
        <h2>Pickup orders</h2>
        <OrderBoard orders={orders} onAction={handleAction} />
      </section>
    </main>
  );
}
