"""Bot Detection: Traffic Analytics.

Detection pipelines for platform abuse: fake accounts, scraping,
metric inflation (downloads/likes) and coordinated bot waves, built on
synthetic traffic, account and behavioural data.

All data is synthetic and seeded. Nothing here describes a real
platform, real users, or real abuse campaigns.
"""

__all__ = ["features", "anomaly", "clustering", "classifier", "evaluation", "pipeline"]
