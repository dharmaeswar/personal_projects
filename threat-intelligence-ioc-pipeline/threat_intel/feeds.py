"""Synthetic threat-intelligence feeds.

Every record here is invented for this portfolio project: the feed names,
indicator values, actor names and campaign labels are synthetic. No real
threat actor, victim, infrastructure or indicator is described, and nothing
here is a claim about any real threat activity.
"""

FEEDS = [
    {
        "feed_id": "open-source-feed",
        "feed_name": "Open-Source Threat Feed",
        "reliability": 0.6,
        "records": [
            {"value": "185.220.101.47", "kind": "ipv4", "first_seen": "2026-11-20",
             "threat_type": "c2", "campaign": "synthetic-campaign-aurora",
             "ttps": ["T1071.001", "T1027"], "confidence": 62},
            {"value": "malicious-update.example.net", "kind": "domain", "first_seen": "2026-11-21",
             "threat_type": "phishing", "campaign": "synthetic-campaign-aurora",
             "ttps": ["T1566.002", "T1204.002"], "confidence": 58},
            {"value": "http://185.220.101.47/payload.bin", "kind": "url", "first_seen": "2026-11-20",
             "threat_type": "malware-delivery", "campaign": "synthetic-campaign-aurora",
             "ttps": ["T1105", "T1027"], "confidence": 66},
            {"value": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
             "kind": "sha256", "first_seen": "2026-11-22", "threat_type": "malware",
             "campaign": "synthetic-campaign-aurora", "ttps": ["T1059.001", "T1027"], "confidence": 71},
            {"value": "198.51.100.23", "kind": "ipv4", "first_seen": "2026-11-24",
             "threat_type": "scanner", "campaign": None,
             "ttps": ["T1595.002"], "confidence": 41},
        ],
    },
    {
        "feed_id": "commercial-feed",
        "feed_name": "Commercial Threat Feed",
        "reliability": 0.85,
        "records": [
            {"value": "185.220.101.47", "kind": "ipv4", "first_seen": "2026-11-19",
             "threat_type": "c2", "campaign": "synthetic-campaign-aurora",
             "ttps": ["T1071.001"], "confidence": 78},
            {"value": "malicious-update.example.net", "kind": "domain", "first_seen": "2026-11-20",
             "threat_type": "phishing", "campaign": "synthetic-campaign-aurora",
             "ttps": ["T1566.002"], "confidence": 74},
            {"value": "203.0.113.88", "kind": "ipv4", "first_seen": "2026-11-23",
             "threat_type": "c2", "campaign": "synthetic-campaign-boreal",
             "ttps": ["T1071.001", "T1573.002"], "confidence": 81},
            {"value": "invoice-lure.example.org", "kind": "domain", "first_seen": "2026-11-23",
             "threat_type": "phishing", "campaign": "synthetic-campaign-boreal",
             "ttps": ["T1566.001", "T1204.002"], "confidence": 69},
            {"value": "d41d8cd98f00b204e9800998ecf8427e", "kind": "md5", "first_seen": "2026-11-24",
             "threat_type": "malware", "campaign": "synthetic-campaign-boreal",
             "ttps": ["T1204.002"], "confidence": 64},
        ],
    },
    {
        "feed_id": "internal-honeypot",
        "feed_name": "Internal Honeypot Observations",
        "reliability": 0.7,
        "records": [
            {"value": "203.0.113.88", "kind": "ipv4", "first_seen": "2026-11-25",
             "threat_type": "c2", "campaign": "synthetic-campaign-boreal",
             "ttps": ["T1071.001"], "confidence": 70},
            {"value": "192.0.2.146", "kind": "ipv4", "first_seen": "2026-11-26",
             "threat_type": "brute-force", "campaign": None,
             "ttps": ["T1110.001"], "confidence": 55},
            {"value": "http://invoice-lure.example.org/doc.zip", "kind": "url", "first_seen": "2026-11-25",
             "threat_type": "malware-delivery", "campaign": "synthetic-campaign-boreal",
             "ttps": ["T1105"], "confidence": 68},
            {"value": "BAD VALUE !!", "kind": "ipv4", "first_seen": "2026-11-26",
             "threat_type": "c2", "campaign": None, "ttps": [], "confidence": 10},
            {"value": "198.51.100.23", "kind": "ipv4", "first_seen": "2026-11-25",
             "threat_type": "scanner", "campaign": None,
             "ttps": ["T1595.002"], "confidence": 48},
        ],
    },
]


def all_records():
    """Yield (feed, record) pairs for every feed in the bundle."""
    for feed in FEEDS:
        for record in feed["records"]:
            yield feed, record
