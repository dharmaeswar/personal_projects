"""Legacy IdP -> Entra-style migration register (synthetic, local).

Models the BNSF-style identity migration workflow: inventory legacy
junctions, register each app with the new IdP, generate a gateway
config for apps that cannot change yet, track phishing-resistant MFA
(passkey/YubiKey) enrollment, and record validation / failover /
backup-restore test results before cutover. No real IdP is contacted.
"""
from dataclasses import dataclass, field

PROTOCOLS = {"saml", "oidc", "oauth2", "header"}
MFA_METHODS = {"passkey", "yubikey", "legacy_token"}


@dataclass
class LegacyApp:
    name: str
    junction: str
    protocol: str
    owner: str
    can_change: bool = True
    entra_app_id: str | None = None
    gateway_config: dict | None = None
    tests: list = field(default_factory=list)

    @property
    def migrated(self) -> bool:
        return self.entra_app_id is not None and all(
            t["passed"] for t in self.tests if t["kind"] == "validation"
        ) and any(t["kind"] == "validation" for t in self.tests)


class MigrationRegister:
    def __init__(self):
        self.apps: dict[str, LegacyApp] = {}
        self.mfa: dict[str, set] = {}

    def inventory(self, name, junction, protocol, owner, can_change=True):
        if name in self.apps:
            raise ValueError(f"duplicate app {name}")
        if protocol not in PROTOCOLS:
            raise ValueError(f"unknown protocol {protocol}")
        if not owner:
            raise ValueError("owner required")
        app = LegacyApp(name, junction, protocol, owner, can_change)
        self.apps[name] = app
        return app

    def register_in_entra(self, name):
        app = self._get(name)
        if app.entra_app_id:
            raise ValueError(f"{name} already registered")
        app.entra_app_id = f"entra-{abs(hash(name)) % 10**8:08d}"
        if not app.can_change:
            app.gateway_config = {
                "junction": app.junction,
                "upstream_auth": "entra-oidc",
                "downstream": "legacy-header",
                "inject_headers": ["x-user-id", "x-groups"],
                "strip_inbound_identity_headers": True,
            }
        return app

    def record_test(self, name, kind, passed, note=""):
        if kind not in {"validation", "failover", "backup_restore"}:
            raise ValueError(f"unknown test kind {kind}")
        app = self._get(name)
        if not app.entra_app_id:
            raise ValueError("register in Entra before testing")
        app.tests.append({"kind": kind, "passed": bool(passed), "note": note})
        return app

    def cutover_ready(self, name) -> bool:
        app = self._get(name)
        kinds = {t["kind"] for t in app.tests if t["passed"]}
        return app.migrated and {"failover", "backup_restore"} <= kinds

    def enroll_mfa(self, user, method):
        if method not in MFA_METHODS:
            raise ValueError(f"unknown MFA method {method}")
        self.mfa.setdefault(user, set()).add(method)

    def retire_legacy_mfa(self, user):
        methods = self.mfa.get(user, set())
        if not (methods & {"passkey", "yubikey"}):
            raise ValueError("phishing-resistant method required before retiring legacy")
        methods.discard("legacy_token")

    def progress(self):
        total = len(self.apps)
        done = sum(1 for a in self.apps.values() if self.cutover_ready(a.name))
        return {"total": total, "cutover_ready": done,
                "remaining": [n for n in self.apps if not self.cutover_ready(n)]}

    def _get(self, name):
        if name not in self.apps:
            raise KeyError(name)
        return self.apps[name]
