"""G4 provider idempotency + recovery capability classification.

Classifies execution targets (tool identity / action type) by what recovery
semantics they support. Used by the execution outbox to decide whether an
uncertain/expired execution may be retried automatically, must be reconciled,
or must remain uncertain.

Capabilities:
- native_idempotency     provider accepts an idempotency key and dedupes retries
- remote_status_lookup   provider exposes execution status by id/key
- safe_read_only_retry   repeating the call has no side effects
- non_idempotent         repeating may duplicate external side effects
- unknown                semantics not known / not supported

IMPORTANT: local fencing/leases do not prevent external side effects unless the
provider also enforces fencing or idempotency. This module only classifies; it
never assumes provider guarantees that were not verified.
"""

from __future__ import annotations

from typing import Optional

NATIVE_IDEMPOTENCY = "native_idempotency"
REMOTE_STATUS_LOOKUP = "remote_status_lookup"
SAFE_READ_ONLY_RETRY = "safe_read_only_retry"
NON_IDEMPOTENT = "non_idempotent"
UNKNOWN = "unknown"

CAPABILITIES = (
    NATIVE_IDEMPOTENCY,
    REMOTE_STATUS_LOOKUP,
    SAFE_READ_ONLY_RETRY,
    NON_IDEMPOTENT,
    UNKNOWN,
)

# Explicit adapter capability registry (keyed by runtime/tool prefix).
# Rationale documented in PROVIDER_IDEMPOTENCY_CAPABILITY_MATRIX.md.
ADAPTER_CAPABILITIES: dict[str, dict] = {
    "generic": {
        "capability": NON_IDEMPOTENT,
        "reason": "LLM/tool invocation with provider-side spend; no native idempotency key "
                  "accepted by the generic adapter. Unknown outcome requires reconciliation.",
    },
    "openclaw": {
        "capability": UNKNOWN,
        "reason": "External CLI subprocess; no status lookup or idempotency contract.",
    },
    "codex": {
        "capability": UNKNOWN,
        "reason": "External CLI runtime (codex) — no idempotency/status contract.",
    },
    "claude_code": {
        "capability": UNKNOWN,
        "reason": "External CLI runtime — no idempotency/status contract.",
    },
    "opencode": {
        "capability": UNKNOWN,
        "reason": "External CLI runtime — no idempotency/status contract.",
    },
    "webmcp": {
        "capability": NON_IDEMPOTENT,
        "reason": "UI/browser actions (click/submit) mutate external app state; not idempotent.",
    },
    "parallel_block": {
        "capability": NON_IDEMPOTENT,
        "reason": "Fan-out block; children may have side effects and are not individually "
                  "idempotent.",
    },
    # Mock/test provider used only in isolated verification. It enforces the
    # G3 deterministic provider_idempotency_key on a provider-side effect ledger.
    "mock_idempotent": {
        "capability": NATIVE_IDEMPOTENCY,
        "reason": "Test provider with native idempotency (provider-side ledger keyed by "
                  "provider_idempotency_key).",
    },
    "mock_non_idempotent": {
        "capability": NON_IDEMPOTENT,
        "reason": "Test provider without idempotency support.",
    },
    "mock_unknown": {
        "capability": UNKNOWN,
        "reason": "Test provider with unknown recovery semantics.",
    },
    "mock_read_only": {
        "capability": SAFE_READ_ONLY_RETRY,
        "reason": "Test provider that is safe to retry (read-only).",
    },
}


def resolve_provider_key(tool_identity: Optional[str], action_type: Optional[str] = None) -> str:
    """Derive the capability registry key from tool_identity/action_type."""
    tool = (tool_identity or "").strip()
    if tool.startswith("webmcp:"):
        return "webmcp"
    if tool == "parallel_block":
        return "parallel_block"
    if tool.startswith("runtime:"):
        return tool.split(":", 1)[1] or "unknown"
    if tool.startswith("agent:"):
        # agent:<id>:runtime:<runtime>
        if ":runtime:" in tool:
            runtime = tool.rsplit(":runtime:", 1)[1]
            return runtime or "generic"
        return "generic"
    if tool.startswith("mock:"):
        return tool.split(":", 1)[1]
    if tool in ADAPTER_CAPABILITIES:
        return tool
    return "unknown"


def capability_for(tool_identity: Optional[str], action_type: Optional[str] = None) -> str:
    """Return the capability name for a tool identity."""
    key = resolve_provider_key(tool_identity, action_type)
    entry = ADAPTER_CAPABILITIES.get(key)
    if entry is None:
        return UNKNOWN
    return entry["capability"]


def capability_details(tool_identity: Optional[str], action_type: Optional[str] = None) -> dict:
    key = resolve_provider_key(tool_identity, action_type)
    entry = ADAPTER_CAPABILITIES.get(key)
    if entry is None:
        return {"provider": key, "capability": UNKNOWN,
                "reason": "no capability entry (fail-safe: unknown)"}
    return {"provider": key, **entry}


def allows_automatic_retry(capability: str) -> bool:
    """Only read-only-safe operations may be retried automatically.

    native_idempotency providers may be retried ONLY through an explicit
    authorized recovery path preserving the same provider_idempotency_key
    (see execution_service.recover_intent), never blindly on lease expiry.
    """
    return capability == SAFE_READ_ONLY_RETRY


def permits_idempotent_redispatch(capability: str) -> bool:
    """True when a recovery attempt may redispatch with the SAME idempotency key."""
    return capability in (NATIVE_IDEMPOTENCY, SAFE_READ_ONLY_RETRY)
