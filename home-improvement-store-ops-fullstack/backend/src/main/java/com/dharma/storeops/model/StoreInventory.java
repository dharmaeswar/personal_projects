package com.dharma.storeops.model;

/** One inventory row: how many units of a SKU a single store holds. */
public class StoreInventory {
    private String storeId;
    private String sku;
    private int onHand;
    private int reserved;

    public StoreInventory() {
    }

    public StoreInventory(String storeId, String sku, int onHand, int reserved) {
        this.storeId = storeId;
        this.sku = sku;
        this.onHand = onHand;
        this.reserved = reserved;
    }

    public int available() {
        return onHand - reserved;
    }

    public String getStoreId() { return storeId; }
    public void setStoreId(String storeId) { this.storeId = storeId; }
    public String getSku() { return sku; }
    public void setSku(String sku) { this.sku = sku; }
    public int getOnHand() { return onHand; }
    public void setOnHand(int onHand) { this.onHand = onHand; }
    public int getReserved() { return reserved; }
    public void setReserved(int reserved) { this.reserved = reserved; }
}
