"""HIPAA-style PII masking and role-based access, local stand-in.

Production equivalent: Databricks Unity Catalog column masking /
row-level security plus audit logging. The local stand-in enforces the
same rule: the "analyst" role only ever sees masked agent PII; the
"admin" role may see clear values, but every clear read is written to
the audit log. Masking is deterministic so tests and demos are stable.
"""


def mask_name(first, last):
    return f"{first[0]}. {last[0]}***"


def mask_email(email):
    local, _, domain = email.partition("@")
    return f"{local[0]}***@{domain}" if domain else "***"


def mask_license(license_no):
    return "***-" + license_no[-2:]


def mask_agent(agent):
    """Return a copy of an agent row with all PII fields masked."""
    out = dict(agent)
    out["first_name"] = agent["first_name"][0] + "."
    out["last_name"] = "***"
    out["email"] = mask_email(agent["email"])
    out["license_no"] = mask_license(agent["license_no"])
    return out


class AccessControl:
    """Role-gated agent reads with an append-only audit trail."""

    def __init__(self):
        self.audit = []

    def read_agents(self, agents, role, user):
        if role == "analyst":
            self.audit.append({"user": user, "role": role,
                               "access": "masked", "rows": len(agents)})
            return [mask_agent(a) for a in agents]
        if role == "admin":
            self.audit.append({"user": user, "role": role,
                               "access": "CLEAR-PII", "rows": len(agents)})
            return [dict(a) for a in agents]
        raise ValueError(f"unknown role: {role}")
