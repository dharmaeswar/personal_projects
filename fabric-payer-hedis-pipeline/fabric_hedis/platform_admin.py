"""Fabric environment administration: workspaces, capacity, gateways,
access, and disaster-recovery / business-continuity readiness.

The Commercial Data Engineer administers the Fabric environments the
pipelines run in: capacity must have headroom, the on-premises gateway
must be up for hybrid sources, access is granted through groups and
service principals (never to individuals on production), and every
environment must pass a DR checklist (RTO/RPO defined, backup present,
recovery tested recently, geo-redundant storage).

All of this is a local model: the checks run against plain dicts that
describe an environment the way a Fabric admin API response would.
No Fabric or Azure service is called.
"""

DR_TEST_WINDOW_DAYS = 90


def check_capacity(capacity):
    """Check a Fabric capacity dict. Returns a list of problems."""
    problems = []
    usage = capacity.get("usage_pct")
    if usage is None:
        problems.append("capacity usage unknown")
    elif usage > 90:
        problems.append("capacity %s is at %d%% usage (over 90%%)"
                        % (capacity.get("name", "?"), usage))
    elif usage > 80:
        problems.append("capacity %s is at %d%% usage (warning over 80%%)"
                        % (capacity.get("name", "?"), usage))
    if capacity.get("sku") in (None, ""):
        problems.append("capacity SKU is not set")
    return problems


def gateway_status(gateway):
    """Return 'up', 'degraded', or 'down' for a gateway dict."""
    if not gateway.get("online", False):
        return "down"
    if gateway.get("errors_24h", 0) > 0:
        return "degraded"
    return "up"


class AccessControl:
    """Group/service-principal access to Fabric workspaces.

    Grants are given to groups and service principals; a user gets
    access only through a group they belong to. Production workspaces
    never grant direct user access.
    """

    def __init__(self):
        self.groups = {}       # group -> set of members
        self.grants = []       # (principal, workspace, role)
        self.service_principals = set()

    def add_group(self, group, members):
        self.groups[group] = set(members)

    def add_service_principal(self, name):
        self.service_principals.add(name)

    def grant(self, principal, workspace, role):
        if principal.startswith("sp:"):
            if principal[3:] not in self.service_principals:
                raise ValueError("unknown service principal %s" % principal)
        elif principal.startswith("group:"):
            if principal[6:] not in self.groups:
                raise ValueError("unknown group %s" % principal)
        else:
            raise ValueError("grants go to groups or service principals, "
                             "not individual users: %s" % principal)
        self.grants.append((principal, workspace, role))

    def can_access(self, user, workspace, role):
        """True when the user reaches the role via a group, or a service
        principal holds it. Direct user grants do not exist."""
        for principal, ws, granted_role in self.grants:
            if ws != workspace or granted_role != role:
                continue
            if principal.startswith("group:"):
                if user in self.groups.get(principal[6:], set()):
                    return True
            elif principal.startswith("sp:"):
                if user == principal[3:]:
                    return True
        return False


def dr_readiness(environment):
    """Check DR / business-continuity readiness. Returns a list of
    gaps; an empty list means the environment is DR-ready."""
    gaps = []
    if not environment.get("rto_hours"):
        gaps.append("RTO is not defined")
    if not environment.get("rpo_hours"):
        gaps.append("RPO is not defined")
    if not environment.get("backup_enabled", False):
        gaps.append("backup is not enabled")
    if not environment.get("geo_redundant_storage", False):
        gaps.append("storage is not geo-redundant")
    last_test = environment.get("last_recovery_test_days_ago")
    if last_test is None:
        gaps.append("no recovery test on record")
    elif last_test > DR_TEST_WINDOW_DAYS:
        gaps.append("last recovery test was %d days ago (limit %d)"
                    % (last_test, DR_TEST_WINDOW_DAYS))
    if not environment.get("runbook_present", False):
        gaps.append("recovery runbook is missing")
    return gaps


def environment_parity(envs):
    """Compare dev/staging against prod. Returns a list of drift
    notes for capacity SKU, region, and gateway for each env."""
    prod = envs.get("prod", {})
    drift = []
    for name, env in envs.items():
        if name == "prod":
            continue
        for key in ("capacity_sku", "region", "gateway"):
            if env.get(key) != prod.get(key):
                drift.append("%s: %s is %r, prod is %r"
                             % (name, key, env.get(key), prod.get(key)))
    return drift
