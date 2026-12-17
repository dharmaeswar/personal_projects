# Deny-by-default authorization for secret access.
#
# A service identity may read a secret only when a policy rule grants it:
# the rule names the service, the action and a resource pattern (fnmatch
# glob, e.g. "payments/*"). Anything not explicitly granted is denied,
# and every check is logged by the caller. This models the authn/authz
# half of Trust Infra: identity first, then a least-privilege decision.
import fnmatch

# Default policy: narrow, per-team scopes. No wildcard service, no "*"
# action anywhere -- a new service gets nothing until a rule is added.
DEFAULT_POLICIES = [
    {"service": "checkout-api", "actions": ["read"],
     "resources": ["payments/*", "checkout/*"]},
    {"service": "payments-worker", "actions": ["read"],
     "resources": ["payments/*"]},
    {"service": "trust-operator", "actions": ["read", "rotate", "revoke"],
     "resources": ["*"]},
    {"service": "oncall-tooling", "actions": ["read"],
     "resources": ["shared/*"]},
]


class Authorizer:
    def __init__(self, policies=None):
        self.policies = list(DEFAULT_POLICIES if policies is None else policies)

    def add_policy(self, service, actions, resources):
        self.policies.append({"service": service, "actions": list(actions),
                              "resources": list(resources)})

    def allowed(self, service, action, resource):
        """True only when a rule grants this exact service/action/resource."""
        for rule in self.policies:
            if rule["service"] != service:
                continue
            if action not in rule["actions"]:
                continue
            if any(fnmatch.fnmatchcase(resource, pat)
                   for pat in rule["resources"]):
                return True
        return False

    def check(self, service, action, resource):
        """Decision plus the reason, so denials are explainable in one line."""
        if self.allowed(service, action, resource):
            return {"allowed": True, "reason": "policy grants %s %s on %s"
                    % (service, action, resource)}
        return {"allowed": False,
                "reason": "deny by default: no policy grants %s %s on %s"
                % (service, action, resource)}
