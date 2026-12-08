package com.dharma.storeops.model;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;

public class Product {
    @NotBlank
    private String sku;
    @NotBlank
    private String name;
    @NotBlank
    private String department;
    @NotNull
    @DecimalMin(value = "0.01", message = "price must be positive")
    private BigDecimal price;
    private String unit;

    public Product() {
    }

    public Product(String sku, String name, String department, BigDecimal price, String unit) {
        this.sku = sku;
        this.name = name;
        this.department = department;
        this.price = price;
        this.unit = unit;
    }

    public String getSku() { return sku; }
    public void setSku(String sku) { this.sku = sku; }
    public String getName() { return name; }
    public void setName(String name) { this.name = name; }
    public String getDepartment() { return department; }
    public void setDepartment(String department) { this.department = department; }
    public BigDecimal getPrice() { return price; }
    public void setPrice(BigDecimal price) { this.price = price; }
    public String getUnit() { return unit; }
    public void setUnit(String unit) { this.unit = unit; }
}
