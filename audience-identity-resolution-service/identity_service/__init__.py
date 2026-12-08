"""Audience Identity Resolution Service.

A small, dependency-free model of the identity layer behind an ad
platform like FreeWheel's: it links the identifiers one person leaves
across devices and channels (device IDs, cookie IDs, mobile ad IDs,
hashed emails) into a single identity graph, builds per-identity
profiles from event streams, and evaluates audience segments against
those profiles through a JSON API.

All data is synthetic and local. Nothing here describes a real
FreeWheel or Comcast system, a real advertiser, or a real person.
"""

__all__ = ["graph", "ingest", "profiles", "segments", "metrics", "api", "audience_export", "trigger_feed"]
