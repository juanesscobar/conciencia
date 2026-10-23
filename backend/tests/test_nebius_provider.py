"""Nebius Token Factory provider - registry, defaults, cost and request shape."""

from types import SimpleNamespace

from app.services.llm_harness import get_provider, list_providers
from app.services.llm_harness.providers.nebius import NebiusAdapter
from app.services.llm_harness.base import UsageMetrics


def test_nebius_is_registered():
    assert "nebius" in list_providers()
    assert isinstance(get_provider("nebius"), NebiusAdapter)


def test_nebius_defaults_point_to_token_factory():
    adapter = NebiusAdapter()
    assert adapter.default_base_url == "https://api.tokenfactory.nebius.com/v1"
    assert adapter.default_model == "nvidia/Nemotron-3_5-Lightning"


def test_nebius_cost_uses_public_nemotron_pricing():
    adapter = NebiusAdapter()
    usage = UsageMetrics(prompt_tokens=1_000_000, completion_tokens=1_000_000)
    # Lightning: $0.06 input + $0.24 output per 1M tokens.
    assert adapter.calculate_cost(usage, "nvidia/Nemotron-3_5-Lightning") == 0.30


def test_nebius_execute_sends_openai_compatible_request(monkeypatch):
    calls = {}

    class FakeCompletions:
        def create(self, **kwargs):
            calls.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))],
                model=kwargs["model"],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )

    class FakeClient:
        def __init__(self, **kwargs):
            calls["client"] = kwargs
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr("app.services.llm_harness.providers.nebius.OpenAI", FakeClient)

    result = NebiusAdapter().execute(
        messages=[{"role": "user", "content": "ping"}],
        model="nvidia/Nemotron-3_5-Lightning",
        api_key="test-key",
    )

    assert result.output == "OK"
    assert result.provider == "nebius"
    assert result.model == "nvidia/Nemotron-3_5-Lightning"
    assert result.usage.prompt_tokens == 10
    assert result.usage.completion_tokens == 5
    assert calls["model"] == "nvidia/Nemotron-3_5-Lightning"
    assert calls["client"]["base_url"] == "https://api.tokenfactory.nebius.com/v1"
