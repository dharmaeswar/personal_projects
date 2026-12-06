package com.dharma.banking.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/**
 * Checkout request. paymentMethod is CARD (cardNumber required, routed by BIN
 * through the switch) or WALLET (walletId required, a tokenized digital-wallet
 * reference — the full wallet token is never stored or logged).
 */
public class CheckoutRequest {
    @NotBlank(message = "cartId is required")
    private String cartId;

    @NotBlank(message = "accountId is required")
    private String accountId;

    @NotBlank(message = "currency is required")
    @Pattern(regexp = "[A-Z]{3}", message = "currency must be a 3-letter ISO code")
    private String currency;

    @NotBlank(message = "paymentMethod is required")
    @Pattern(regexp = "CARD|WALLET", message = "paymentMethod must be CARD or WALLET")
    private String paymentMethod;

    @Pattern(regexp = "\\d{13,19}", message = "cardNumber must be 13-19 digits")
    private String cardNumber;

    private String walletId;

    /** Client-supplied idempotency key: replaying the same key returns the original order instead of charging twice. */
    private String idempotencyKey;

    public String getCartId() { return cartId; }
    public void setCartId(String cartId) { this.cartId = cartId; }
    public String getAccountId() { return accountId; }
    public void setAccountId(String accountId) { this.accountId = accountId; }
    public String getCurrency() { return currency; }
    public void setCurrency(String currency) { this.currency = currency; }
    public String getPaymentMethod() { return paymentMethod; }
    public void setPaymentMethod(String paymentMethod) { this.paymentMethod = paymentMethod; }
    public String getCardNumber() { return cardNumber; }
    public void setCardNumber(String cardNumber) { this.cardNumber = cardNumber; }
    public String getWalletId() { return walletId; }
    public void setWalletId(String walletId) { this.walletId = walletId; }
    public String getIdempotencyKey() { return idempotencyKey; }
    public void setIdempotencyKey(String idempotencyKey) { this.idempotencyKey = idempotencyKey; }
}
