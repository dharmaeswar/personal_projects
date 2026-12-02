"""Comms Data Platform — data foundations behind the LLM communication products.

Added for the Carvana Senior Data Engineer (Nurture team) role: the
Nurture LLM Platform needs data foundations and services that connect
LLM components to the rest of the platform — versioned prompt
templates, a redacted log of every LLM call (inputs, outputs, tokens,
cost, latency) for training and monitoring, point-in-time feature
snapshots for model training, and a drift check on model outputs. This
module is the local, stdlib-only model of those services. No LLM is
called here: callers pass in the text an LLM would return, and the
module governs, logs, and measures it.

All data here is synthetic. No real Carvana, customer, or campaign
data is used, and nothing here ran in production.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Price per 1,000 tokens (synthetic rates for the demo cost model).
MODEL_PRICES = {
    "claude-sonnet": {"input": 0.003, "output": 0.015},
    "gpt-4o": {"input": 0.0025, "output": 0.010},
    "generic": {"input": 0.001, "output": 0.002},
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\b\d{3}[-. ]?\d{3}[-. ]?\d{4}\b")


def redact_pii(text: str) -> str:
    """Redact emails and phone numbers before anything is logged."""
    text = _EMAIL_RE.sub("[EMAIL]", text)
    return _PHONE_RE.sub("[PHONE]", text)


@dataclass
class PromptTemplate:
    name: str
    version: int
    template: str
    variables: tuple

    def render(self, **values) -> str:
        unknown = set(values) - set(self.variables)
        if unknown:
            raise ValueError(f"unknown variables: {sorted(unknown)}")
        missing = set(self.variables) - set(values)
        if missing:
            raise ValueError(f"missing variables: {sorted(missing)}")
        return self.template.format(**values)


class PromptRegistry:
    """Versioned prompt templates (one registry entry per name+version)."""

    def __init__(self):
        self._templates: dict[tuple, PromptTemplate] = {}

    def register(self, name, version, template, variables) -> PromptTemplate:
        key = (name, version)
        if key in self._templates:
            raise ValueError(f"template {name} v{version} already registered")
        entry = PromptTemplate(name, version, template, tuple(variables))
        self._templates[key] = entry
        return entry

    def get(self, name, version) -> PromptTemplate:
        try:
            return self._templates[(name, version)]
        except KeyError:
            raise ValueError(f"no template {name} v{version}") from None

    def latest(self, name) -> PromptTemplate:
        versions = [v for (n, v) in self._templates if n == name]
        if not versions:
            raise ValueError(f"no template {name}")
        return self._templates[(name, max(versions))]


@dataclass
class LLMCallRecord:
    prompt_name: str
    prompt_version: int
    model: str
    input_text: str
    output_text: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cost_usd: float


class LLMCallLog:
    """Append-only, PII-redacted log of LLM calls, with cost accounting."""

    def __init__(self):
        self.records: list[LLMCallRecord] = []

    def log_call(self, prompt_name, prompt_version, model, input_text,
                 output_text, tokens_in, tokens_out, latency_ms) -> LLMCallRecord:
        if tokens_in < 0 or tokens_out < 0:
            raise ValueError("token counts must be >= 0")
        if latency_ms < 0:
            raise ValueError("latency must be >= 0")
        prices = MODEL_PRICES.get(model, MODEL_PRICES["generic"])
        cost = (tokens_in / 1000) * prices["input"] + (tokens_out / 1000) * prices["output"]
        record = LLMCallRecord(
            prompt_name=prompt_name,
            prompt_version=prompt_version,
            model=model,
            input_text=redact_pii(input_text),
            output_text=redact_pii(output_text),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            cost_usd=round(cost, 6),
        )
        self.records.append(record)
        return record

    def summary(self) -> dict:
        total_cost = round(sum(r.cost_usd for r in self.records), 6)
        avg_latency = (
            round(sum(r.latency_ms for r in self.records) / len(self.records), 1)
            if self.records else 0.0
        )
        return {
            "calls": len(self.records),
            "total_tokens_in": sum(r.tokens_in for r in self.records),
            "total_tokens_out": sum(r.tokens_out for r in self.records),
            "total_cost_usd": total_cost,
            "avg_latency_ms": avg_latency,
        }


def build_feature_snapshot(events, as_of_ts: int) -> list[dict]:
    """Point-in-time engagement features per user, as of a timestamp.

    Only events at or before as_of_ts count (no leakage from the
    future). One row per user: messages sent, delivered, opened,
    clicked, open rate, click rate, and last event time. This is the
    snapshot a training job or a monitoring job reads.
    """
    per_user: dict[str, dict] = {}
    for event in events:
        if event.event_ts > as_of_ts:
            continue
        row = per_user.setdefault(
            event.user_id,
            {"sent": 0, "delivered": 0, "opened": 0, "clicked": 0,
             "last_event_ts": 0},
        )
        if event.event_type in row:
            row[event.event_type] += 1
        row["last_event_ts"] = max(row["last_event_ts"], event.event_ts)
    snapshot = []
    for user_id in sorted(per_user):
        row = per_user[user_id]
        sent = row["sent"]
        snapshot.append({
            "user_id": user_id,
            "as_of_ts": as_of_ts,
            "messages_sent": sent,
            "messages_delivered": row["delivered"],
            "messages_opened": row["opened"],
            "messages_clicked": row["clicked"],
            "open_rate": round(row["opened"] / sent, 4) if sent else 0.0,
            "click_rate": round(row["clicked"] / sent, 4) if sent else 0.0,
            "last_event_ts": row["last_event_ts"],
        })
    return snapshot


def drift_check(baseline: dict, current: dict, threshold: float = 0.2) -> dict:
    """Flag metrics whose relative change vs baseline exceeds threshold.

    Compares model-output rates (e.g. open rate, click rate) between a
    baseline window and the current window. A relative move bigger than
    the threshold is a drift flag for the monitoring job.
    """
    flags = []
    for metric, base_value in baseline.items():
        current_value = current.get(metric)
        if current_value is None or base_value == 0:
            continue
        change = (current_value - base_value) / base_value
        if abs(change) > threshold:
            flags.append({
                "metric": metric,
                "baseline": base_value,
                "current": current_value,
                "relative_change": round(change, 4),
            })
    return {"drifted": bool(flags), "flags": flags}


class LLMPlatformService:
    """JSON service connecting LLM components to the rest of the platform.

    One dispatch entry point, structured errors (never exceptions) for
    unknown actions or bad arguments — the same contract style as the
    project's MCP tool server.
    """

    def __init__(self, registry=None, call_log=None):
        self.registry = registry or PromptRegistry()
        self.call_log = call_log or LLMCallLog()

    def handle(self, request: dict) -> dict:
        action = request.get("action")
        try:
            if action == "render_prompt":
                template = self.registry.get(
                    request["prompt_name"], int(request["prompt_version"])
                )
                return {"ok": True, "rendered": template.render(**request.get("variables", {}))}
            if action == "log_call":
                record = self.call_log.log_call(
                    request["prompt_name"], int(request["prompt_version"]),
                    request["model"], request["input_text"], request["output_text"],
                    int(request["tokens_in"]), int(request["tokens_out"]),
                    int(request["latency_ms"]),
                )
                return {"ok": True, "cost_usd": record.cost_usd}
            if action == "call_summary":
                return {"ok": True, "summary": self.call_log.summary()}
            if action == "list_templates":
                names = sorted({name for (name, _) in self.registry._templates})
                return {"ok": True, "templates": names}
            return {"ok": False, "error": f"unknown action: {action}"}
        except (KeyError, ValueError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}
