from __future__ import annotations

import time

import openai

from .base import LLMResult, ProviderError, ProviderRefusal, ProviderTruncated


class OpenAIProvider:
    """OpenAI (or any OpenAI-compatible endpoint via OPENAI_BASE_URL) with strict JSON schema output."""

    def __init__(self, model: str, effort: str | None = None, client: openai.OpenAI | None = None):
        self.model = model
        self.effort = effort
        self.name = f"openai:{model}" + (f"@{effort}" if effort else "")
        self.client = client or openai.OpenAI(max_retries=3, timeout=180.0)

    def complete_json(self, *, system: str, user: str, schema: dict, schema_name: str, max_tokens: int) -> LLMResult:
        extra = {"reasoning_effort": self.effort} if self.effort else {}
        t0 = time.monotonic()
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": schema_name, "schema": schema, "strict": True},
                },
                max_completion_tokens=max_tokens,
                **extra,
            )
        except openai.BadRequestError as e:
            raise ProviderError(f"OpenAI rejected the request (400): {e.message}") from e
        except openai.AuthenticationError as e:
            raise ProviderError("OpenAI authentication failed; set OPENAI_API_KEY") from e
        except openai.RateLimitError as e:
            raise ProviderError("OpenAI rate limit exceeded after retries") from e
        except openai.APIStatusError as e:
            raise ProviderError(f"OpenAI API error {e.status_code}: {e.message}") from e
        except openai.APIConnectionError as e:
            raise ProviderError("Could not reach the OpenAI API") from e
        latency = int((time.monotonic() - t0) * 1000)

        choice = resp.choices[0]
        if getattr(choice.message, "refusal", None):
            raise ProviderRefusal(choice.message.refusal)
        if choice.finish_reason == "length":
            raise ProviderTruncated("Output truncated at max_completion_tokens")
        return LLMResult(
            text=choice.message.content or "",
            model=self.model,
            input_tokens=resp.usage.prompt_tokens if resp.usage else 0,
            output_tokens=resp.usage.completion_tokens if resp.usage else 0,
            latency_ms=latency,
        )
