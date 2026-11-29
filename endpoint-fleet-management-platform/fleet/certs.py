"""Certificates for Wi-Fi and VPN.

Devices need a client certificate to join corporate Wi-Fi or VPN. A
certificate has an expiry day; the store issues, renews, and lists the
certificates that expire within a window so rotation happens before
expiry instead of after an outage.
"""

from dataclasses import dataclass

CERT_KINDS = ("wifi", "vpn")


@dataclass
class Certificate:
    serial: str  # device serial this cert belongs to
    kind: str
    issued_day: int
    expires_day: int
    fingerprint: str

    def __post_init__(self):
        if self.kind not in CERT_KINDS:
            raise ValueError(f"unknown cert kind: {self.kind!r}")
        if self.expires_day <= self.issued_day:
            raise ValueError("certificate must expire after it is issued")

    def days_left(self, today):
        return self.expires_day - today

    def is_expired(self, today):
        return self.days_left(today) <= 0


class CertStore:
    """Certificates keyed by (device serial, kind)."""

    def __init__(self):
        self._certs = {}

    def issue(self, cert):
        key = (cert.serial, cert.kind)
        if key in self._certs and not self._certs[key].is_expired(cert.issued_day):
            return False  # a live cert already exists; renew instead
        self._certs[key] = cert
        return True

    def renew(self, serial, kind, issued_day, expires_day, fingerprint):
        key = (serial, kind)
        if key not in self._certs:
            return False
        self._certs[key] = Certificate(serial, kind, issued_day, expires_day, fingerprint)
        return True

    def get(self, serial, kind):
        return self._certs.get((serial, kind))

    def expiring_within(self, today, days):
        """Certs expiring in the next `days` days (or already expired)."""
        return sorted(
            (c for c in self._certs.values() if c.days_left(today) <= days),
            key=lambda c: c.days_left(today),
        )

    def expired(self, today):
        return [c for c in self._certs.values() if c.is_expired(today)]

    def count(self):
        return len(self._certs)
