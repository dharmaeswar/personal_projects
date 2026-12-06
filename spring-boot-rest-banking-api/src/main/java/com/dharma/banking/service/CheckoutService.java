package com.dharma.banking.service;

import com.dharma.banking.dto.AddCartItemRequest;
import com.dharma.banking.dto.AuthorizePaymentRequest;
import com.dharma.banking.dto.CartResponse;
import com.dharma.banking.dto.CheckoutRequest;
import com.dharma.banking.dto.OrderResponse;
import com.dharma.banking.dto.PaymentResponse;
import com.dharma.banking.model.Cart;
import com.dharma.banking.model.CartItem;
import com.dharma.banking.model.Order;
import com.dharma.banking.switching.SwitchRouter;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Cart and checkout for the cart-to-order flow: build a cart, price it, then
 * check out by authorizing a card or digital-wallet payment against the
 * account. Rules:
 * <ul>
 *   <li>Cart totals are BigDecimal at scale 2; adding the same SKU merges lines.</li>
 *   <li>Checkout authorizes the cart total through {@link PaymentService}: card
 *       payments route by BIN through the switch, wallet payments authorize
 *       against the account without a card number.</li>
 *   <li>A declined authorization records a PAYMENT_DECLINED order — a decline is
 *       a business outcome, not an error — and no order is placed.</li>
 *   <li>Replaying an idempotency key returns the original order instead of
 *       charging twice; the underlying payment authorization is itself idempotent.</li>
 *   <li>Capturing an order settles its authorized payment; only a PLACED order
 *       can be captured.</li>
 *   <li>Logs never include amounts, card numbers, wallet tokens, or full account ids.</li>
 * </ul>
 */
@Service
public class CheckoutService {
    private static final Logger log = LoggerFactory.getLogger(CheckoutService.class);
    private static final String MERCHANT = "Demo Pharmacy Checkout";

    private final PaymentService paymentService;
    /** cart id -> cart, kept in memory for this demo. */
    private final Map<String, Cart> carts = new ConcurrentHashMap<>();
    /** order id -> order, kept in memory for this demo. */
    private final Map<String, Order> orders = new ConcurrentHashMap<>();
    /** idempotencyKey -> original order, kept in memory for this demo. */
    private final Map<String, Order> ordersByIdempotencyKey = new ConcurrentHashMap<>();

    public CheckoutService(PaymentService paymentService) {
        this.paymentService = paymentService;
    }

    public CartResponse createCart(String currency) {
        Cart cart = new Cart(currency);
        carts.put(cart.getId(), cart);
        log.info("Cart created");
        return new CartResponse(cart);
    }

    public CartResponse addItem(String cartId, AddCartItemRequest request) {
        Cart cart = requireCart(cartId);
        if (request.getQuantity() < 1) {
            throw new IllegalArgumentException("quantity must be at least 1");
        }
        cart.addItem(new CartItem(request.getSku(), request.getName(),
                request.getUnitPrice(), request.getQuantity()));
        log.info("Item added to cart");
        return new CartResponse(cart);
    }

    public CartResponse getCart(String cartId) {
        return new CartResponse(requireCart(cartId));
    }

    public OrderResponse checkout(CheckoutRequest request) {
        if (request.getIdempotencyKey() != null
                && ordersByIdempotencyKey.containsKey(request.getIdempotencyKey())) {
            log.info("Duplicate checkout replayed from idempotency key");
            return new OrderResponse(ordersByIdempotencyKey.get(request.getIdempotencyKey()));
        }
        Cart cart = requireCart(request.getCartId());
        if (cart.isEmpty()) {
            throw new IllegalArgumentException("Cannot check out an empty cart");
        }
        if (!cart.getCurrency().equals(request.getCurrency())) {
            throw new IllegalArgumentException("Checkout currency does not match the cart");
        }
        String paymentRef = paymentRefFor(request);
        AuthorizePaymentRequest authorize = new AuthorizePaymentRequest();
        authorize.setAccountId(request.getAccountId());
        authorize.setAmount(cart.subtotal());
        authorize.setCurrency(request.getCurrency());
        authorize.setMerchant(MERCHANT);
        authorize.setIdempotencyKey(request.getIdempotencyKey());
        if ("CARD".equals(request.getPaymentMethod())) {
            authorize.setCardNumber(request.getCardNumber());
        }
        PaymentResponse payment = paymentService.authorize(authorize);
        Order.Status status = "AUTHORIZED".equals(payment.getStatus())
                ? Order.Status.PLACED : Order.Status.PAYMENT_DECLINED;
        Order order = new Order(cart.getId(), request.getAccountId(), cart.subtotal(),
                request.getCurrency(), request.getPaymentMethod(), paymentRef,
                payment.getId(), status);
        orders.put(order.getId(), order);
        if (request.getIdempotencyKey() != null) {
            ordersByIdempotencyKey.put(request.getIdempotencyKey(), order);
        }
        log.info("Checkout finished with order status {}", status);
        return new OrderResponse(order);
    }

    /** Captures a placed order's authorized payment and marks the order COMPLETED. */
    public OrderResponse captureOrder(String orderId) {
        Order order = requireOrder(orderId);
        if (order.getStatus() != Order.Status.PLACED) {
            throw new IllegalStateException(
                    "Order " + order.getStatus() + " cannot be captured");
        }
        paymentService.capture(order.getPaymentId());
        order.setStatus(Order.Status.COMPLETED);
        log.info("Order captured");
        return new OrderResponse(order);
    }

    public OrderResponse getOrder(String orderId) {
        return new OrderResponse(requireOrder(orderId));
    }

    /**
     * Validates the payment method and returns the masked reference stored on the
     * order: the masked PAN for cards (from the switch), or the wallet token's
     * last four characters for wallets. The full card number or wallet token is
     * never kept.
     */
    private String paymentRefFor(CheckoutRequest request) {
        if ("CARD".equals(request.getPaymentMethod())) {
            if (request.getCardNumber() == null || request.getCardNumber().isBlank()) {
                throw new IllegalArgumentException("cardNumber is required for CARD checkout");
            }
            return SwitchRouter.maskPan(request.getCardNumber());
        }
        if ("WALLET".equals(request.getPaymentMethod())) {
            if (request.getWalletId() == null || request.getWalletId().isBlank()) {
                throw new IllegalArgumentException("walletId is required for WALLET checkout");
            }
            String walletId = request.getWalletId();
            return "wallet_..." + walletId.substring(Math.max(0, walletId.length() - 4));
        }
        throw new IllegalArgumentException("paymentMethod must be CARD or WALLET");
    }

    private Cart requireCart(String cartId) {
        Cart cart = carts.get(cartId);
        if (cart == null) {
            throw new IllegalArgumentException("Cart not found: " + cartId);
        }
        return cart;
    }

    private Order requireOrder(String orderId) {
        Order order = orders.get(orderId);
        if (order == null) {
            throw new IllegalArgumentException("Order not found: " + orderId);
        }
        return order;
    }
}
