"""Package for the Model API Gateway."""

from .auth import ApiKey, KeyStore, hash_key
from .canary import CanaryRollout, HealthGate
from .evaluation import BenchmarkResult, EvalCase, EvalHistory, run_benchmark
from .mcp_gateway import (
    AuthorizationError,
    ToolCallResult,
    ToolCallTrace,
    ToolDefinition,
    ToolGateway,
    ToolRegistry,
    ValidationError,
)
from .ratelimit import RateLimiter, TokenBucket
from .router import Backend, ModelRegistry, Router
from .sharding import ConsistentHashRing, ShardRouter, fan_out
from .metering import Meter, UsageRecord, build_invoice, price_for
from .observability import Metrics

__all__ = [
    "ApiKey", "KeyStore", "hash_key",
    "CanaryRollout", "HealthGate",
    "BenchmarkResult", "EvalCase", "EvalHistory", "run_benchmark",
    "AuthorizationError", "ToolCallResult", "ToolCallTrace",
    "ToolDefinition", "ToolGateway", "ToolRegistry", "ValidationError",
    "RateLimiter", "TokenBucket",
    "Backend", "ModelRegistry", "Router",
    "ConsistentHashRing", "ShardRouter", "fan_out",
    "Meter", "UsageRecord", "build_invoice", "price_for",
    "Metrics",
]
