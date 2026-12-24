"""Business Escrow Services prototype hardening: transaction telemetry, controls, recovery."""
from dataclasses import dataclass, field

@dataclass
class EscrowTransaction:
    txn_id: str; amount: float; status: str = "pending"; events: list = field(default_factory=list)
    def transition(self, status):
        allowed={"pending":{"validated","rejected"},"validated":{"released","held"},"held":{"released","rejected"},"released":set(),"rejected":set()}
        if status not in allowed[self.status]: raise ValueError(f"bad transition {self.status}->{status}")
        self.events.append((self.status,status)); self.status=status; return self

def performance_metrics(txns):
    total=len(txns); released=sum(t.status=="released" for t in txns)
    return {"total":total,"released":released,"release_rate":released/total if total else 0.0,
            "amount_released":sum(t.amount for t in txns if t.status=="released")}

def control_checks(txn, limit=1000000):
    checks={"positive_amount":txn.amount>0,"within_limit":txn.amount<=limit,"has_id":bool(txn.txn_id)}
    return {"checks":checks,"passed":all(checks.values())}

def observability_event(txn, level="info"):
    return {"level":level,"txn_id":txn.txn_id,"status":txn.status,"metric":"escrow.transaction","trace":f"escrow-{txn.txn_id}"}

def recovery_plan(error):
    plans={"timeout":"retry with idempotency key and check status","validation":"hold and route to operations review","downstream":"queue, alert, replay after recovery"}
    return plans.get(error,"escalate with runbook and incident record")

def quality_gates(results):
    required=["unit","integration","api","regression","security","performance"]
    return {"passed":all(results.get(k) for k in required),"missing":[k for k in required if not results.get(k)]}

def flow_measures(cycle_days, lead_days, deployments, failures):
    return {"cycle_time":cycle_days,"lead_time":lead_days,"deployment_frequency":deployments,
            "deployment_success_rate":1-(failures/deployments if deployments else 0)}
