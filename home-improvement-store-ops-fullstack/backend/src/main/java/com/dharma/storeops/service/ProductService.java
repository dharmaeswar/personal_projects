package com.dharma.storeops.service;

import com.dharma.storeops.exception.NotFoundException;
import com.dharma.storeops.model.Product;
import com.dharma.storeops.repository.ProductRepository;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class ProductService {
    private final ProductRepository products;

    public ProductService(ProductRepository products) {
        this.products = products;
    }

    public List<Product> list(String department) {
        if (department == null || department.isBlank()) {
            return products.findAll();
        }
        return products.findByDepartment(department);
    }

    public Product get(String sku) {
        return products.findBySku(sku)
                .orElseThrow(() -> new NotFoundException("unknown SKU: " + sku));
    }

    public Product create(Product product) {
        if (products.findBySku(product.getSku()).isPresent()) {
            throw new IllegalArgumentException("SKU already exists: " + product.getSku());
        }
        return products.save(product);
    }
}
