# The operator reconciliation loop.
#
# Desired state is a list of claims (secret claims and certificate
# claims). Each pass compares desired state with the store and acts:
# create a missing secret, rotate a certificate inside its rotation
# window, revoke a certificate whose claim was removed, delete a secret
# whose claim was removed. Every action is audited and counted in the
# returned metrics, so "keep the lights on" work is observable.
import time

from . import audit, certs, crypto


def reconcile(store, master_key, desired_claims, actor="trust-operator",
              now=None):
    """One reconciliation pass. Returns (actions, metrics)."""
    now = time.time() if now is None else now
    actions = []
    metrics = {"secrets_created": 0, "secrets_rotated": 0,
               "secrets_deleted": 0, "certs_issued": 0, "certs_rotated": 0,
               "certs_revoked": 0, "unchanged": 0}
    desired = {c["name"]: c for c in desired_claims}
    for claim in desired_claims:
        store.put_claim(claim["name"], claim["kind"],
                        claim.get("spec", {}), now=now)
        if claim["kind"] == "secret":
            existing = store.get_secret(claim["name"])
            if existing is None:
                value = claim.get("spec", {}).get("value", "")
                envelope = crypto.encrypt(value.encode(), master_key)
                store.put_secret(claim["name"], envelope, now=now)
                actions.append("created secret %s" % claim["name"])
                metrics["secrets_created"] += 1
                audit.append(store, actor, "secret.create", claim["name"],
                             now=now)
            else:
                metrics["unchanged"] += 1
        elif claim["kind"] == "certificate":
            spec = claim.get("spec", {})
            existing = store.get_certificate(claim["name"])
            threshold = spec.get("rotation_threshold_days", 7)
            if existing is None:
                certs.issue_certificate(
                    store, claim["name"], spec.get("subject", claim["name"]),
                    validity_days=spec.get("validity_days", 90),
                    rotation_threshold_days=threshold, now=now)
                actions.append("issued certificate %s" % claim["name"])
                metrics["certs_issued"] += 1
                audit.append(store, actor, "certificate.issue", claim["name"],
                             now=now)
            elif certs.rotation_due(existing, threshold, now):
                certs.issue_certificate(
                    store, claim["name"], spec.get("subject", claim["name"]),
                    validity_days=spec.get("validity_days", 90),
                    rotation_threshold_days=threshold, now=now)
                actions.append("rotated certificate %s" % claim["name"])
                metrics["certs_rotated"] += 1
                audit.append(store, actor, "certificate.rotate", claim["name"],
                             now=now)
            else:
                metrics["unchanged"] += 1
    # Garbage-collect state whose claim was removed.
    for name in store.list_secrets():
        if name not in desired:
            store.delete_secret(name)
            actions.append("deleted orphaned secret %s" % name)
            metrics["secrets_deleted"] += 1
            audit.append(store, actor, "secret.delete", name, now=now)
    for cert in store.list_certificates():
        if cert["name"] not in desired and cert["status"] == "active":
            certs.revoke_certificate(store, cert["name"])
            actions.append("revoked orphaned certificate %s" % cert["name"])
            metrics["certs_revoked"] += 1
            audit.append(store, actor, "certificate.revoke", cert["name"],
                         now=now)
    return actions, metrics
