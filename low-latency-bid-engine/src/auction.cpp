// Bid decision logic: targeting, price computation, budget reservation.
#include "auction.h"

namespace bid {

std::optional<std::int64_t> PriceFor(const AuctionRequest& request,
                                     const Campaign& campaign,
                                     NoBidReason* reason_out) {
    auto fail = [&](NoBidReason r) -> std::optional<std::int64_t> {
        if (reason_out != nullptr) *reason_out = r;
        return std::nullopt;
    };

    // 1. Targeting: the campaign only bids on segments it targets.
    if (!campaign.Targets(request.user_segment)) {
        return fail(NoBidReason::kNoTargeting);
    }

    // 2. Price: base bid scaled by pacing and quality, never above base.
    double scaled = static_cast<double>(campaign.base_bid_cents) * campaign.pacing *
                    campaign.quality;
    std::int64_t price = static_cast<std::int64_t>(scaled);
    if (price < 1) price = 1;

    // 3. Floor: a bid below the reserve price is not a bid.
    if (price <= request.floor_cents) {
        return fail(NoBidReason::kBelowFloor);
    }

    // 4. Budget: a campaign already at its daily budget sits out.
    if (campaign.spent_cents.load(std::memory_order_relaxed) + price >
        campaign.daily_budget_cents) {
        return fail(NoBidReason::kBudgetExhausted);
    }

    if (reason_out != nullptr) *reason_out = NoBidReason::kNone;
    return price;
}

bool Reserve(Campaign& campaign, std::int64_t price_cents) {
    std::int64_t spent = campaign.spent_cents.load(std::memory_order_relaxed);
    while (true) {
        if (spent + price_cents > campaign.daily_budget_cents) return false;
        if (campaign.spent_cents.compare_exchange_weak(
                spent, spent + price_cents, std::memory_order_relaxed)) {
            return true;
        }
        // spent was reloaded by compare_exchange_weak; retry with the new value.
    }
}

}  // namespace bid
