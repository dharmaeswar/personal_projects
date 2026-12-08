// Auction model: one ad-auction request and one advertiser campaign.
//
// Models the Buyercloud ad-serving hot path at a small, honest scale:
// an auction arrives, campaigns are checked for targeting and budget,
// and a bid price is computed from a base bid, a pacing factor and a
// quality score. All data is synthetic; nothing here talks to a real
// exchange, DSP, or advertiser.
#pragma once

#include <atomic>
#include <cstdint>
#include <optional>
#include <string>

namespace bid {

// One incoming auction: a single ad slot on a publisher page.
struct AuctionRequest {
    std::uint64_t id = 0;
    int user_segment = 0;          // coarse audience segment id
    std::int64_t floor_cents = 0;  // reserve price, cents
    std::uint64_t enqueued_ns = 0; // steady-clock time the request entered the queue
};

// One advertiser campaign bidding in the auction.
struct Campaign {
    std::uint64_t id = 0;
    std::string name;
    std::int64_t base_bid_cents = 0;    // bid before pacing / quality scaling
    std::int64_t daily_budget_cents = 0;
    double pacing = 1.0;                // 0..1, spend-rate control
    double quality = 1.0;               // 0..1, predicted relevance / CTR proxy
    // Audience segments this campaign targets, as a bitmask (segment n
    // is targeted when bit n is set). A mask test is one AND against a
    // set lookup, which matters when this runs 200 times per auction.
    std::uint32_t segment_mask = 0;

    bool Targets(int segment) const {
        return segment >= 0 && segment < 32 &&
               ((segment_mask >> segment) & 1u) != 0;
    }

    // Spend so far. Atomic so worker threads can reserve budget without a
    // lock; the reserve uses compare-exchange so spend never exceeds budget.
    std::atomic<std::int64_t> spent_cents{0};

    Campaign() = default;
    Campaign(const Campaign&) = delete;
    Campaign& operator=(const Campaign&) = delete;
};

// A bid the engine is willing to place.
struct Bid {
    std::uint64_t campaign_id = 0;
    std::int64_t price_cents = 0;
};

// Why an auction produced no bid (for the no-bid breakdown in metrics).
enum class NoBidReason { kNone, kNoTargeting, kBudgetExhausted, kBelowFloor };

// Pure decision logic: no I/O, no side effects. Returns the price this
// campaign would bid, or the reason it cannot bid. Call Reserve() only
// for the winning campaign, so losing bids never consume budget.
std::optional<std::int64_t> PriceFor(const AuctionRequest& request,
                                     const Campaign& campaign,
                                     NoBidReason* reason_out);

// Atomically reserves `price_cents` against the campaign budget.
// False when the reservation would exceed the daily budget.
bool Reserve(Campaign& campaign, std::int64_t price_cents);

}  // namespace bid
