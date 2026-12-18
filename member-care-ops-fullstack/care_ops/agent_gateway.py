"""MCP/A2A-style agent gateway for member care operations (Elevance update).

Deterministic, offline, synthetic data only. Models the shape of an
API-gateway-fronted microservice exposing MCP tools and an A2A agent card:
schema-validated tools, TF-IDF RAG over synthetic member guidance, TTL
caching, per-client rate limiting, and call metrics. No live AWS, AgentCore,
Apigee, LangGraph, or model API is called or claimed.
"""
from __future__ import annotations
import math, re, time
from collections import Counter, defaultdict

GUIDANCE = [
    ("benefits", "Members can view deductible, out of pocket maximum and copay amounts in the member portal benefits summary."),
    ("prior-auth", "Prior authorization requests need the procedure code, diagnosis code and clinical notes before review."),
    ("claims", "Claim status shows received, in review, approved or denied with the explanation of benefits document."),
    ("pharmacy", "Prescription refills can be requested when thirty days remain; specialty drugs need prior authorization."),
    ("appointments", "Members can book primary care appointments and set reminders one day before the visit."),
    ("appeals", "A denied claim can be appealed within sixty days with supporting medical records attached."),
]

def _tokens(text): return re.findall(r"[a-z0-9]+", text.lower())

class GuidanceIndex:
    """Small TF-IDF RAG retriever over synthetic guidance documents."""
    def __init__(self, docs=GUIDANCE):
        self.docs = docs
        self.df = Counter()
        self.tf = []
        for _, text in docs:
            counts = Counter(_tokens(text)); self.tf.append(counts)
            self.df.update(counts.keys())
    def search(self, query, top_k=3):
        q = Counter(_tokens(query)); scored = []
        for (doc_id, text), tf in zip(self.docs, self.tf):
            score = sum(c * tf.get(t, 0) * math.log(1 + len(self.docs) / (1 + self.df[t])) for t, c in q.items())
            if score > 0: scored.append({"doc_id": doc_id, "text": text, "score": round(score, 4)})
        return sorted(scored, key=lambda r: -r["score"])[:top_k]

class ToolError(ValueError): pass

class AgentGateway:
    """MCP-style tool registry behind gateway cache/rate-limit controls."""
    def __init__(self, members=None, rate_limit=5, cache_ttl=60, clock=time.monotonic):
        self.members = members or {"MBR-0001": {"member_id": "MBR-0001", "plan": "PPO", "risk_band": "moderate"},
                                   "MBR-0002": {"member_id": "MBR-0002", "plan": "HMO", "risk_band": "low"}}
        self.index = GuidanceIndex(); self.rate_limit = rate_limit
        self.cache_ttl = cache_ttl; self.clock = clock
        self._cache = {}; self._calls = defaultdict(list); self.metrics = Counter()
        self.tools = {
            "member_lookup": ({"member_id": str}, self._member_lookup),
            "guidance_search": ({"query": str}, lambda a: {"results": self.index.search(a["query"])}),
            "claim_status": ({"claim_id": str}, self._claim_status),
        }
    def agent_card(self):
        """A2A-style agent card advertising skills for other agents."""
        return {"name": "member-care-agent", "version": "1.0",
                "skills": sorted(self.tools), "input_modes": ["text"], "output_modes": ["json"]}
    def list_tools(self):
        return [{"name": n, "input_schema": {k: v.__name__ for k, v in s.items()}}
                for n, (s, _) in sorted(self.tools.items())]
    def _member_lookup(self, args):
        m = self.members.get(args["member_id"])
        if not m: raise ToolError(f"unknown member {args['member_id']}")
        return dict(m)
    def _claim_status(self, args):
        return {"claim_id": args["claim_id"], "status": "in_review", "synthetic": True}
    def call_tool(self, client_id, name, args):
        now = self.clock()
        recent = [t for t in self._calls[client_id] if now - t < 60]
        if len(recent) >= self.rate_limit:
            self.metrics["rate_limited"] += 1; raise ToolError("rate limit exceeded")
        recent.append(now); self._calls[client_id] = recent
        if name not in self.tools: raise ToolError(f"unknown tool {name}")
        schema, handler = self.tools[name]
        for key, typ in schema.items():
            if key not in args or not isinstance(args[key], typ):
                raise ToolError(f"argument {key} must be {typ.__name__}")
        cache_key = (name, tuple(sorted(args.items())))
        hit = self._cache.get(cache_key)
        if hit and now - hit[0] < self.cache_ttl:
            self.metrics["cache_hits"] += 1; return hit[1]
        result = handler(args); self._cache[cache_key] = (now, result)
        self.metrics["tool_calls"] += 1; return result
    def route_task(self, client_id, task):
        """A2A-style task routing: pick a tool from the task intent."""
        text = task.lower()
        if "claim" in text: return self.call_tool(client_id, "claim_status", {"claim_id": "CLM-1001"})
        if "member" in text: return self.call_tool(client_id, "member_lookup", {"member_id": "MBR-0001"})
        return self.call_tool(client_id, "guidance_search", {"query": task})

if __name__ == "__main__":
    gw = AgentGateway()
    print(gw.agent_card())
    print(gw.call_tool("demo", "guidance_search", {"query": "how do I appeal a denied claim"}))
