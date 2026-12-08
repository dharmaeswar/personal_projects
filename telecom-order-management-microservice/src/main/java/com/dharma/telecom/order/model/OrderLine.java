package com.dharma.telecom.order.model;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import java.math.BigDecimal;

/** One line on an order: a plan code plus a quantity of lines/seats. */
public class OrderLine {
    @NotBlank
    private String planCode;
    @Min(1)
    private int quantity;
    @DecimalMin(value = "0.01", inclusive = true)
    private BigDecimal unitPrice;

    public OrderLine() {
    }

    public OrderLine(String planCode, int quantity, BigDecimal unitPrice) {
        this.planCode = planCode;
        this.quantity = quantity;
        this.unitPrice = unitPrice;
    }

    public String getPlanCode() {
        return planCode;
    }

    public void setPlanCode(String planCode) {
        this.planCode = planCode;
    }

    public int getQuantity() {
        return quantity;
    }

    public void setQuantity(int quantity) {
        this.quantity = quantity;
    }

    public BigDecimal getUnitPrice() {
        return unitPrice;
    }

    public void setUnitPrice(BigDecimal unitPrice) {
        this.unitPrice = unitPrice;
    }

    public BigDecimal lineTotal() {
        return unitPrice.multiply(BigDecimal.valueOf(quantity));
    }
}
