"""AWS-style automation workflow model (synthetic, stdlib only).

Models the logic of a Python/AWS automation service: SQS-like queue with
visibility timeout and dead-letter queue, Step Functions-like state machine
with retries, Lambda-like handlers, CloudWatch-like metric alarms, SNS-like
notifications, and agentic tool-calling guardrails. No real AWS account,
Lambda, SQS, SNS, Step Functions or CloudWatch service is called or claimed.
"""
from dataclasses import dataclass, field

@dataclass
class Message:
    body: dict
    idempotency_key: str
    receives: int = 0
    visible_at: float = 0.0

class Queue:
    """SQS-like queue: visibility timeout, redrive to DLQ, idempotent send."""
    def __init__(self, max_receives=3, visibility_timeout=30.0):
        self.max_receives=max_receives; self.visibility_timeout=visibility_timeout
        self._msgs=[]; self.dlq=[]; self._seen=set()
    def send(self, body, idempotency_key):
        if idempotency_key in self._seen: return False
        self._seen.add(idempotency_key); self._msgs.append(Message(body,idempotency_key)); return True
    def receive(self, now=0.0):
        for m in self._msgs:
            if m.visible_at<=now:
                m.receives+=1; m.visible_at=now+self.visibility_timeout
                if m.receives>self.max_receives:
                    self._msgs.remove(m); self.dlq.append(m); return None
                return m
        return None
    def ack(self, msg):
        if msg in self._msgs: self._msgs.remove(msg); return True
        return False
    def depth(self): return len(self._msgs)

class Notifier:
    """SNS-like topic fan-out to in-memory subscribers."""
    def __init__(self): self.subscribers={}; self.published=[]
    def subscribe(self, topic, fn): self.subscribers.setdefault(topic,[]).append(fn)
    def publish(self, topic, payload):
        self.published.append((topic,payload))
        return [fn(payload) for fn in self.subscribers.get(topic,[])]

class Metrics:
    """CloudWatch-like metric store with threshold alarms."""
    def __init__(self): self.values={}
    def put(self, name, value): self.values.setdefault(name,[]).append(value)
    def average(self, name):
        v=self.values.get(name,[]); return sum(v)/len(v) if v else 0.0
    def alarm(self, name, threshold):
        return "ALARM" if self.average(name)>threshold else "OK"

@dataclass
class Step:
    name: str
    handler: object
    max_retries: int = 2

class Workflow:
    """Step Functions-like sequential workflow with retry + catch-to-notify."""
    def __init__(self, steps, notifier=None, metrics=None):
        self.steps=steps; self.notifier=notifier; self.metrics=metrics or Metrics()
    def run(self, payload):
        state=dict(payload); history=[]
        for step in self.steps:
            attempt=0
            while True:
                try:
                    state=step.handler(state); history.append((step.name,"ok",attempt)); break
                except Exception as exc:
                    attempt+=1; self.metrics.put("errors",1)
                    if attempt>step.max_retries:
                        history.append((step.name,"failed",attempt))
                        if self.notifier: self.notifier.publish("failures",{"step":step.name,"error":str(exc)})
                        return {"status":"FAILED","state":state,"history":history}
        self.metrics.put("errors",0)
        return {"status":"SUCCEEDED","state":state,"history":history}

class ToolGuard:
    """Agentic tool-calling guardrail: allowlist, arg check, approval gate."""
    def __init__(self, allowed, destructive=()):
        self.allowed=set(allowed); self.destructive=set(destructive); self.audit=[]
    def call(self, tool, args, approved=False):
        if tool not in self.allowed:
            self.audit.append((tool,"denied-not-allowed")); return {"ok":False,"reason":"tool not allowed"}
        if tool in self.destructive and not approved:
            self.audit.append((tool,"denied-needs-approval")); return {"ok":False,"reason":"approval required"}
        if not isinstance(args, dict):
            self.audit.append((tool,"denied-bad-args")); return {"ok":False,"reason":"args must be an object"}
        self.audit.append((tool,"allowed")); return {"ok":True,"tool":tool,"args":args}

def demo():
    q=Queue(); q.send({"job":"reconcile"},"k1"); q.send({"job":"reconcile"},"k1")
    n=Notifier(); alerts=[]; n.subscribe("failures", lambda p: alerts.append(p))
    wf=Workflow([Step("validate",lambda s:{**s,"valid":True}),
                 Step("publish",lambda s:{**s,"published":True})], notifier=n)
    msg=q.receive(); result=wf.run(msg.body); q.ack(msg)
    return {"queue_depth":q.depth(),"dlq":len(q.dlq),"workflow":result["status"],"alerts":len(alerts)}

if __name__=="__main__":
    print(demo())
