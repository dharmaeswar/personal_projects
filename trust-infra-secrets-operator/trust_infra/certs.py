# Certificate issuance, rotation and revocation.
#
# Certificates here are RECORDS, not real X.509 objects: each one carries
# a subject, a serial, a SHA-256 fingerprint over its identity fields, and
# a validity window. That is enough to model the workload the Trust Infra
# team owns -- issue, watch expiry, rotate before expiry, revoke -- without
# pretending to run a real CA. Rotation is due when the remaining lifetime
# drops below the configured threshold (default 7 days).
import hashlib
import time
import uuid

DAY = 86400


def issue_certificate(store, name, subject, validity_days=90,
                      rotation_threshold_days=7, now=None):
    """Issue (or re-issue) a certificate record and persist it."""
    now = time.time() if now is None else now
    not_before = now
    not_after = now + validity_days * DAY
    serial = uuid.uuid4().hex
    fingerprint = hashlib.sha256(
        "|".join([subject, serial, str(not_before),
                  str(not_after)]).encode()).hexdigest()
    cert = {"name": name, "subject": subject, "serial": serial,
            "fingerprint": fingerprint, "not_before": not_before,
            "not_after": not_after, "status": "active"}
    version = store.put_certificate(cert)
    cert["version"] = version
    cert["rotation_threshold_days"] = rotation_threshold_days
    return cert


def rotation_due(cert, threshold_days=7, now=None):
    """True when an active cert is inside its rotation window or expired."""
    now = time.time() if now is None else now
    if cert["status"] != "active":
        return False
    return (cert["not_after"] - now) <= threshold_days * DAY


def revoke_certificate(store, name):
    """Mark a certificate revoked; returns False when it does not exist."""
    cert = store.get_certificate(name)
    if cert is None:
        return False
    cert["status"] = "revoked"
    store.put_certificate(cert)
    return True


def expiring_soon(store, threshold_days=7, now=None):
    """Active certificates inside the rotation window, soonest first."""
    now = time.time() if now is None else now
    due = [c for c in store.list_certificates()
           if rotation_due(c, threshold_days, now)]
    return sorted(due, key=lambda c: c["not_after"])
