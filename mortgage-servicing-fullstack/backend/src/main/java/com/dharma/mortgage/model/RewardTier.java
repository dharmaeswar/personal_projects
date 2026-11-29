package com.dharma.mortgage.model;

/**
 * Reward tier for a field agent's rewards account, derived from lifetime
 * points earned. These are demo thresholds for the Field Rewards portfolio,
 * not a real insurer's program:
 * <ul>
 *   <li>BRONZE — fewer than 1,000 lifetime points.</li>
 *   <li>SILVER — 1,000 to 4,999 lifetime points.</li>
 *   <li>GOLD — 5,000 or more lifetime points.</li>
 * </ul>
 * A redemption never lowers the tier: tiers reward lifetime activity, not
 * the current balance.
 */
public enum RewardTier {
    BRONZE,
    SILVER,
    GOLD;

    public static RewardTier forLifetimePoints(long lifetimePoints) {
        if (lifetimePoints >= 5_000) {
            return GOLD;
        }
        if (lifetimePoints >= 1_000) {
            return SILVER;
        }
        return BRONZE;
    }
}
