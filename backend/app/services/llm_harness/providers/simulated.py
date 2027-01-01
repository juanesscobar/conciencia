"""Simulated provider adapter - deterministic, offline, zero cost.

Used by the local CLI profile (`conciencia setup --local` / `conciencia demo`).
It never performs network calls, never requires an API key and always reports
``cost_usd = 0.0`` so simulated costs cannot be confused with real spend.
"""

import time
from typing import List, Dict, Optional

from ..base import ProviderAdapter, HarnessResult, UsageMetrics


class SimulatedAdapter(ProviderAdapter):
    """Deterministic offline provider used by the local/simulated profile."""

    provider_name = "simulated"
    default_model = "simulated-deterministic"
    default_base_url = "http://simulated.local"

    def execute(
        self,
        messages: List[Dict[str, str]],
        model: str,
        api_key: str,
        base_url: Optional[str] = None,
        max_tokens: int = 2000,
        temperature: float = 0.4,
        timeout_seconds: int = 60,
    ) -> HarnessResult:
        start = time.time()
        task = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                task = (message.get("content") or "").strip()
                break
        excerpt = task[-400:] if len(task) > 400 else task
        prompt_tokens = max(1, len(" ".join(m.get("content") or "" for m in messages)) // 4)
        completion_tokens = 48
        output = (
            "[SIMULATED] Deterministic local response (no external calls, $0).\n"
            f"model: {model or self.default_model}\n"
            f"task: {excerpt[:200]}"
        )
        usage = UsageMetrics(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
            cost_usd=0.0,
        )
        return HarnessResult(
            output=output,
            provider=self.provider_name,
            model=model or self.default_model,
            usage=usage,
            latency_ms=int((time.time() - start) * 1000),
            metadata={"simulated": True},
        )

    def calculate_cost(self, usage: UsageMetrics, model: str) -> float:
        return 0.0

    def get_pricing(self, model: str) -> Dict[str, float]:
        return {"input": 0.0, "output": 0.0}
