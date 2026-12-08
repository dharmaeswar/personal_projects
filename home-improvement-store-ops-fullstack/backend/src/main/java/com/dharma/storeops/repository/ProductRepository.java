package com.dharma.storeops.repository;

import com.dharma.storeops.model.Product;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Repository;

/**
 * In-memory catalog. A production deployment backs this with PostgreSQL;
 * the seed rows below are synthetic demo data, not a real assortment.
 */
@Repository
public class ProductRepository {
    private final Map<String, Product> products = new LinkedHashMap<>();

    public ProductRepository() {
        save(new Product("LMBR-2X4-8", "2x4 Stud Lumber 8 ft", "Lumber", new BigDecimal("4.98"), "each"));
        save(new Product("PNT-INT-1G", "Interior Latex Paint, 1 gal", "Paint", new BigDecimal("34.98"), "gallon"));
        save(new Product("DRL-KIT-20V", "20V Cordless Drill Kit", "Tools", new BigDecimal("99.00"), "kit"));
        save(new Product("PLB-PIPE-10", "PVC Pipe 10 ft, 2 in", "Plumbing", new BigDecimal("12.47"), "each"));
        save(new Product("ELC-WIRE-250", "Romex Wire 250 ft, 12/2", "Electrical", new BigDecimal("89.98"), "roll"));
        save(new Product("HDW-SCR-100", "Wood Screws #8 x 2 in, 100 ct", "Hardware", new BigDecimal("8.98"), "box"));
    }

    public Product save(Product product) {
        products.put(product.getSku(), product);
        return product;
    }

    public Optional<Product> findBySku(String sku) {
        return Optional.ofNullable(products.get(sku));
    }

    public List<Product> findAll() {
        return new ArrayList<>(products.values());
    }

    public List<Product> findByDepartment(String department) {
        return products.values().stream()
                .filter(p -> p.getDepartment().equalsIgnoreCase(department))
                .toList();
    }
}
