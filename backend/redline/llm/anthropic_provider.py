from __future__ import annotations

import time

import anthropic

from .base import LLMResult, ProviderError, ProviderRefusal, ProviderTruncated

# Models that accept the server-side refusal fallback ("default" routing by refusal category).
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    """Claude via the official Anthropic SDK, using structured outputs (output_config.format)."""

    def __init__(self, model: str, effort: str | None = None, client: anthropic.Anthropic | None = None):
        self.model = model
        # Opus 5.5 / Haiku 5.5 default to "medium"; set it explicitly so evals are reproducible.
        self.effort = effort or "medium"
        self.name = f"anthropic:{model}@{self.effort}"
        self.client = client or anthropic.Anthropic(max_retries=3, timeout=180.0)

    def complete_json(self, *, system: str, user: str, schema: dict, schema_name: str, max_tokens: int) -> LLMResult:
        kwargs = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
        )
        t0 = time.monotonic()
        try:
            if self.model in FALLBACK_MODELS:
                resp = self.client.beta.messages.create(**kwargs, betas=[FALLBACK_BETA], fallbacks="default")
            else:
                resp = self.client.messages.create(**kwargs)
        except anthropic.BadRequestError as e:
            raise ProviderError(f"Anthropic rejected the request (400): {e.message}") from e
        except anthropic.AuthenticationError as e:
            raise ProviderError("Anthropic authentication failed; set ANTHROPIC_API_KEY") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("Anthropic rate limit exceeded after retries") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Could not reach the Anthropic API") from e
        latency = int((time.monotonic() - t0) * 1000)

        if resp.stop_reason == "refusal":
            category = getattr(resp.stop_details, "category", None) if resp.stop_details else None
            raise ProviderRefusal(f"Model declined the request (category={category})")
        if resp.stop_reason == "max_tokens":
            raise ProviderTruncated("Output truncated at max_tokens")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if text is None:
            raise ProviderError("No text block in response")
        u = resp.usage
        input_tokens = u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        return LLMResult(
            text=text, model=resp.model, input_tokens=input_tokens, output_tokens=u.output_tokens, latency_ms=latency
        )
