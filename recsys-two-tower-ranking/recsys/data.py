"""Synthetic retail interaction data for a personalization recommender.

All data is synthetic and seeded (seed 42 by default). No real user,
company, or Target data is used anywhere in this project.

Design notes
------------
* Users and items each get a latent preference vector (``true_user`` /
  ``true_item``). Click and purchase probabilities are generated from the
  dot product of those vectors plus popularity and price effects, so a
  learned two-tower model has real signal to recover.
* ``generate_interactions`` returns one row per *impression* (a user being
  shown an item). ``clicked`` / ``purchased`` are the labels.
* ``time_split`` splits by timestamp so no future information leaks into
  training. ``build_history_features`` only ever looks at events strictly
  before the impression timestamp, so history features are leakage-free
  by construction.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CATEGORIES = [
    "apparel", "beauty", "electronics", "grocery", "home",
    "kids", "sports", "toys",
]

SCHEMA = {
    "user_id": "int64",
    "item_id": "int64",
    "timestamp": "datetime64[ns]",
    "category": "object",
    "price": "float64",
    "clicked": "int64",
    "purchased": "int64",
}


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def generate_catalog(n_items: int = 300, seed: int = 42) -> pd.DataFrame:
    """Generate a synthetic retail catalog of ``n_items`` products."""
    rng = np.random.default_rng(seed)
    categories = rng.choice(CATEGORIES, size=n_items)
    # Log-normal prices, category-dependent scale, clipped to a sane range.
    base = {"apparel": 35, "beauty": 22, "electronics": 120, "grocery": 8,
            "home": 45, "kids": 25, "sports": 55, "toys": 28}
    scale = np.array([base[c] for c in categories])
    prices = np.round(rng.lognormal(mean=np.log(scale), sigma=0.6), 2)
    prices = np.clip(prices, 2.0, 900.0)
    # Popularity is a latent item quality score in (0, 1).
    popularity = rng.beta(2.0, 5.0, size=n_items)
    # Latent item factors used to *generate* the labels (not shown to models).
    latent = rng.normal(0, 1, size=(n_items, 8))
    items = pd.DataFrame({
        "item_id": np.arange(n_items),
        "category": categories,
        "price": prices,
        "popularity": popularity,
    })
    items.attrs["latent"] = latent
    return items


def generate_users(n_users: int = 500, seed: int = 42) -> pd.DataFrame:
    """Generate synthetic users with a latent taste vector and price band."""
    rng = np.random.default_rng(seed + 1)
    latent = rng.normal(0, 1, size=(n_users, 8))
    price_affinity = rng.normal(0, 1, size=n_users)  # +ve: prefers premium
    users = pd.DataFrame({
        "user_id": np.arange(n_users),
        "price_affinity": price_affinity,
    })
    users.attrs["latent"] = latent
    return users


def generate_interactions(
    n_users: int = 500,
    n_items: int = 300,
    n_days: int = 30,
    impressions_per_user_day: int = 6,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate seeded synthetic impression/click/purchase logs.

    Returns one row per impression with columns ``user_id, item_id,
    timestamp, category, price, clicked, purchased``. Click probability
    depends on the latent user-item affinity, item popularity and price
    affinity; purchase is conditional on a click.
    """
    rng = np.random.default_rng(seed)
    users = generate_users(n_users, seed=seed)
    items = generate_catalog(n_items, seed=seed)
    user_latent = users.attrs["latent"]
    item_latent = items.attrs["latent"]

    start = pd.Timestamp("2026-10-01")
    rows = []
    for day in range(n_days):
        for user in range(n_users):
            # Each user sees a mix: mostly items close to their taste
            # (affinity-ranked candidates) plus some random exploration.
            scores = item_latent @ user_latent[user]
            scores = scores + 1.5 * items["popularity"].to_numpy()
            top = np.argsort(-scores)[:40]
            n_show = impressions_per_user_day
            shown = rng.choice(top, size=min(n_show, 30), replace=False)
            shown = np.concatenate([
                shown,
                rng.choice(n_items, size=max(0, n_show - len(shown)),
                           replace=False),
            ])[:n_show]
            for item_id in shown:
                affinity = float(item_latent[item_id] @ user_latent[user])
                pop = float(items["popularity"].iloc[item_id])
                price = float(items["price"].iloc[item_id])
                price_term = -0.25 * abs(np.log(price / 40.0)
                                         - 0.3 * users["price_affinity"].iloc[user])
                logit = -4.3 + 0.45 * affinity + 1.0 * pop + price_term
                p_click = _sigmoid(np.array([logit]))[0]
                clicked = int(rng.random() < p_click)
                purchased = 0
                if clicked:
                    p_buy = _sigmoid(np.array(
                        [-2.5 + 0.3 * affinity - 0.15 * np.log(price / 40.0)]))[0]
                    purchased = int(rng.random() < p_buy)
                rows.append({
                    "user_id": user,
                    "item_id": int(item_id),
                    "timestamp": start + pd.Timedelta(days=day)
                    + pd.Timedelta(minutes=int(rng.integers(0, 1440))),
                    "category": items["category"].iloc[item_id],
                    "price": price,
                    "clicked": clicked,
                    "purchased": purchased,
                })
    df = pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
    return df


def time_split(df: pd.DataFrame, train_days: int = 20,
               val_days: int = 5) -> dict[str, pd.DataFrame]:
    """Split by timestamp: train / validation / test with no overlap.

    Default: days 0-19 train, 20-24 validation, 25-29 test (30-day log).
    """
    start = df["timestamp"].min().normalize()
    train_end = start + pd.Timedelta(days=train_days)
    val_end = train_end + pd.Timedelta(days=val_days)
    return {
        "train": df[df["timestamp"] < train_end].copy(),
        "validation": df[(df["timestamp"] >= train_end)
                         & (df["timestamp"] < val_end)].copy(),
        "test": df[df["timestamp"] >= val_end].copy(),
    }


def build_history_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add leakage-free history features to an impression log.

    Call this on the FULL log before splitting by time: each impression's
    features use only events before it, so there is no leakage, and
    validation/test features correctly include earlier-window history.
    Splitting first and then building features would wrongly reset every
    window's history to zero.

    For each impression, features are computed only from events with a
    strictly earlier timestamp for the same user:

    * ``user_prior_clicks`` -- clicks by this user before this impression
    * ``user_category_click_rate`` -- user's click rate in this item's
      category before this impression (0.0 if unseen)
    * ``item_prior_ctr`` -- item click-through rate before this impression
    * ``user_days_since_last_click`` -- days since the user's last click
      (``-1`` if none yet)
    """
    df = df.sort_values("timestamp").reset_index(drop=True)
    out = df.copy()
    out["user_prior_clicks"] = 0
    out["user_category_click_rate"] = 0.0
    out["item_prior_ctr"] = 0.0
    out["user_days_since_last_click"] = -1.0

    # Walk in timestamp order, maintaining running per-user / per-item state.
    user_clicks: dict[int, int] = {}
    user_imps: dict[int, int] = {}
    user_cat_clicks: dict[tuple[int, str], int] = {}
    user_cat_imps: dict[tuple[int, str], int] = {}
    item_clicks: dict[int, int] = {}
    item_imps: dict[int, int] = {}
    user_last_click: dict[int, pd.Timestamp] = {}

    for i, row in df.iterrows():
        u, it, cat = int(row["user_id"]), int(row["item_id"]), row["category"]
        ts = row["timestamp"]
        out.at[i, "user_prior_clicks"] = user_clicks.get(u, 0)
        ci = user_cat_clicks.get((u, cat), 0)
        ii = user_cat_imps.get((u, cat), 0)
        out.at[i, "user_category_click_rate"] = ci / ii if ii else 0.0
        ic, im = item_clicks.get(it, 0), item_imps.get(it, 0)
        out.at[i, "item_prior_ctr"] = ic / im if im else 0.0
        last = user_last_click.get(u)
        out.at[i, "user_days_since_last_click"] = (
            (ts - last).total_seconds() / 86400.0 if last is not None else -1.0
        )
        # Update state with this event *after* the features are recorded.
        user_imps[u] = user_imps.get(u, 0) + 1
        user_cat_imps[(u, cat)] = user_cat_imps.get((u, cat), 0) + 1
        item_imps[it] = item_imps.get(it, 0) + 1
        if row["clicked"]:
            user_clicks[u] = user_clicks.get(u, 0) + 1
            user_cat_clicks[(u, cat)] = user_cat_clicks.get((u, cat), 0) + 1
            item_clicks[it] = item_clicks.get(it, 0) + 1
            user_last_click[u] = ts
    return out
