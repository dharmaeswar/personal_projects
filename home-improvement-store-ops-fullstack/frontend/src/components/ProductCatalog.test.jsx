import { render, screen } from '@testing-library/react';
import ProductCatalog from './ProductCatalog';

const PRODUCTS = [
  { sku: 'PNT-INT-1G', name: 'Interior Latex Paint, 1 gal', department: 'Paint', price: 34.98, unit: 'gallon' },
  { sku: 'DRL-KIT-20V', name: '20V Cordless Drill Kit', department: 'Tools', price: 99.0, unit: 'kit' },
];

test('renders each product with its price', () => {
  render(<ProductCatalog products={PRODUCTS} />);
  expect(screen.getByText('Interior Latex Paint, 1 gal')).toBeInTheDocument();
  expect(screen.getByText('$34.98')).toBeInTheDocument();
  expect(screen.getByText('20V Cordless Drill Kit')).toBeInTheDocument();
  expect(screen.getByText('$99.00')).toBeInTheDocument();
});

test('shows an empty message with no products', () => {
  render(<ProductCatalog products={[]} />);
  expect(screen.getByText('No products found.')).toBeInTheDocument();
});
