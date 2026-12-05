"""End-to-end demo: AI Gateway + MCP Tool Gateway + evaluation + canary.

Runs the full arc of the platform in one script, all synthetic:

1. A model request routes through the gateway router with failover.
2. An agent calls a tool through the MCP Tool Gateway (scoped,
   schema-validated, traced).
3. A benchmark run scores the new model version; the eval history
   decides whether it is safe.
4. The canary controller promotes the version 5% -> 25% -> 100%
   while its health gates pass.

Usage: python run_platform_demo.py
"""

from gateway.canary import CanaryRollout, HealthGate
from gateway.evaluation import EvalCase, EvalHistory, run_benchmark
from gateway.mcp_gateway import ToolDefinition, ToolGateway
from gateway.router import Backend, ModelRegistry, Router


def main():
    # 1. Routing: two backends for one model; the slow one is down.
    registry = ModelRegistry()
    registry.register(Backend("vertex-gemini-a", "gemini-flash",
                              base_latency_ms=180, capacity=100))
    down = Backend("bedrock-claude-b", "gemini-flash",
                   base_latency_ms=220, capacity=100)
    down.healthy = False
    registry.register(down)
    router = Router(registry)
    backend, _reason = router.route("gemini-flash")
    print(f"1. Routed gemini-flash to healthy backend: {backend.backend_id}")

    # 2. MCP Tool Gateway: an agent looks up a cost estimate tool.
    gateway = ToolGateway()
    gateway.register(ToolDefinition(
        name="estimate_cost",
        description="Estimate the token cost of a prompt before sending it.",
        input_schema={"type": "object", "required": ["model", "prompt_tokens"],
                      "properties": {
                          "model": {"type": "string"},
                          "prompt_tokens": {"type": "integer", "minimum": 1},
                      }},
        output_schema={"type": "object", "required": ["cost_usd"],
                       "properties": {"cost_usd": {"type": "number"}}},
        handler=lambda args: {"cost_usd": round(args["prompt_tokens"] * 0.00001, 4)},
        version="1.0",
        scopes=["cost:read"],
    ))
    result = gateway.call("estimate_cost",
                          {"model": "gemini-flash", "prompt_tokens": 1200},
                          scopes=["cost:read"])
    print(f"2. MCP tool call ok: {result.result} "
          f"(trace steps: {[s['step'] for s in result.trace.to_dict()['steps']]})")

    # 3. Continuous evaluation: benchmark the candidate version.
    cases = [EvalCase(f"prompt {i}", expected="yes", category="routing")
             for i in range(20)]
    history = EvalHistory()
    history.record(run_benchmark(
        cases, lambda c: ("yes", 150.0)))
    candidate = run_benchmark(cases, lambda c: ("yes", 140.0))
    history.record(candidate)
    print(f"3. Benchmark: accuracy {candidate.accuracy:.0%}, "
          f"p95 {candidate.latency_p95_ms:.0f}ms, "
          f"rollback needed: {history.should_rollback() or 'no'}")

    # 4. Canary: promote while health gates pass.
    rollout = CanaryRollout("gateway-2.4.0")
    rollout.start()
    for health in (HealthGate(0.002, 210, 0.97),
                   HealthGate(0.003, 230, 0.96),
                   HealthGate(0.001, 200, 0.97)):
        rollout.advance(health)
    print(f"4. Canary complete: {rollout.is_complete()}, "
          f"traffic on new version: {rollout.traffic_fraction():.0%}")


if __name__ == "__main__":
    main()
