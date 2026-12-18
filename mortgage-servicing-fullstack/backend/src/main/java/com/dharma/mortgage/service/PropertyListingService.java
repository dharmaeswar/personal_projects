package com.dharma.mortgage.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Service;

/**
 * Property listings and offers for a real-estate marketplace (Xome-style):
 * listings move LISTED -> UNDER_OFFER -> SOLD, offers below 80% of asking
 * price are flagged low, and search filters by city and max price.
 * Synthetic demo data only; no real listings or buyers.
 */
@Service
public class PropertyListingService {
    public enum Status { LISTED, UNDER_OFFER, SOLD }
    public record Listing(String id, String city, String state, int beds,
                          BigDecimal askingPrice, Status status,
                          BigDecimal bestOffer) {}
    public record OfferResult(Listing listing, boolean lowOffer,
                              BigDecimal offerToAskingRatio) {}

    private final Map<String, Listing> store = new ConcurrentHashMap<>();
    private int seq = 0;

    public synchronized Listing create(String city, String state, int beds,
                                       BigDecimal askingPrice) {
        if (city == null || city.isBlank() || state == null || state.isBlank())
            throw new IllegalArgumentException("city and state required");
        if (beds < 0) throw new IllegalArgumentException("beds >= 0");
        if (askingPrice == null || askingPrice.signum() <= 0)
            throw new IllegalArgumentException("askingPrice > 0");
        Listing l = new Listing("LST-" + (++seq), city, state, beds,
                askingPrice.setScale(2, RoundingMode.HALF_UP), Status.LISTED, null);
        store.put(l.id(), l);
        return l;
    }

    public List<Listing> search(String city, BigDecimal maxPrice) {
        List<Listing> out = new ArrayList<>();
        for (Listing l : store.values()) {
            if (city != null && !city.equalsIgnoreCase(l.city())) continue;
            if (maxPrice != null && l.askingPrice().compareTo(maxPrice) > 0) continue;
            out.add(l);
        }
        out.sort(Comparator.comparing(Listing::askingPrice));
        return out;
    }

    public synchronized OfferResult makeOffer(String id, BigDecimal offer) {
        Listing l = require(id);
        if (l.status() == Status.SOLD)
            throw new IllegalStateException("listing already sold");
        if (offer == null || offer.signum() <= 0)
            throw new IllegalArgumentException("offer > 0");
        BigDecimal best = l.bestOffer() == null || offer.compareTo(l.bestOffer()) > 0
                ? offer.setScale(2, RoundingMode.HALF_UP) : l.bestOffer();
        Listing updated = new Listing(l.id(), l.city(), l.state(), l.beds(),
                l.askingPrice(), Status.UNDER_OFFER, best);
        store.put(id, updated);
        BigDecimal ratio = offer.divide(l.askingPrice(), 4, RoundingMode.HALF_UP);
        return new OfferResult(updated, ratio.compareTo(new BigDecimal("0.80")) < 0, ratio);
    }

    public synchronized Listing markSold(String id) {
        Listing l = require(id);
        if (l.status() != Status.UNDER_OFFER)
            throw new IllegalStateException("only UNDER_OFFER listings can be sold");
        Listing sold = new Listing(l.id(), l.city(), l.state(), l.beds(),
                l.askingPrice(), Status.SOLD, l.bestOffer());
        store.put(id, sold);
        return sold;
    }

    private Listing require(String id) {
        Listing l = store.get(id);
        if (l == null) throw new IllegalArgumentException("unknown listing " + id);
        return l;
    }
}
