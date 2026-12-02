"""Token-based standard USD estimates, including guard/retries/reasoning tokens.

Rates verified 2026-11-09; estimates exclude tax, custom discounts and free tiers.
Unknown models fail early rather than quietly claiming zero cost. Cached input is
conservatively charged at the ordinary input rate, so caching discounts aren't assumed.
"""

import json
from time import perf_counter

# Standard per-million input/output tokens; no batch API is used.
RATES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-5-nano": (0.05, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}
SOURCES = {
    "openai": "https://developers.openai.com/api/docs/pricing",
    "gemini": "https://ai.google.dev/gemini-api/docs/pricing",
}


def rate_for(model: str) -> tuple[float, float]:
    for name in sorted(RATES, key=len, reverse=True):
        if model == name or model.startswith(name + "-20"):
            return RATES[name]
    raise ValueError(f"No verified cost rate for {model}. Add its official rate before running.")


class MeteredProvider:
    """Count every underlying call, including invalid answers and independent repairs."""

    def __init__(self, provider, events: list[dict]) -> None:
        self.provider, self.events = provider, events
        self.name, self.model = provider.name, provider.model
        self.rates = rate_for(self.model)

    def generate_json(self, system, user, schema, **kwargs) -> str:
        start = perf_counter()
        try:
            raw = self.provider.generate_json(system, user, schema, **kwargs)
        except Exception:
            # Service failures may have unknown billing. Never misreport them as free.
            usage = getattr(self.provider, "last_usage", None)
            self._record(start, schema, usage, failed=True)
            raise
        self._record(start, schema, getattr(self.provider, "last_usage", None))
        try:
            public = json.loads(raw)
            if isinstance(public, dict):
                public.pop("reasoning", None)
                self.events[-1]["public_output"] = public
        except ValueError:
            self.events[-1]["invalid_json"] = True
        return raw

    def _record(self, start, schema, usage, failed=False) -> None:
        known = isinstance(usage, dict) and "input_tokens" in usage and "output_tokens" in usage
        cost = (
            (
                (usage["input_tokens"] * self.rates[0] + usage["output_tokens"] * self.rates[1])
                / 1_000_000
            )
            if known
            else None
        )
        self.events.append(
            {
                "model": self.model,
                "schema": schema.__name__,
                "latency_seconds": perf_counter() - start,
                "failed": failed,
                "usage": usage if known else None,
                "estimated_cost_usd": cost,
            }
        )
