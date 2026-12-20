"""Model-agnostic provider layer.

Every provider implements one method, `complete_json`, which sends a system prompt and a
user message and returns text that must conform to a JSON schema. Provider-specific
features (structured outputs, refusal fallbacks, effort levels) live in the adapters.
Validation, retries and grounding checks live above this layer (analysis/structured.py),
so they behave identically for every vendor.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel

from .pricing import cost_usd


class ProviderError(RuntimeError):
    """Transient or unknown provider failure (network, 5xx, rate limit after SDK retries)."""


class ProviderRefusal(ProviderError):
    """The model declined the request (safety stop)."""


class ProviderTruncated(ProviderError):
    """Output hit max_tokens before the JSON was complete."""


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int

    @property
    def cost_usd(self) -> float:
        return cost_usd(self.model, self.input_tokens, self.output_tokens)


class LLMProvider(Protocol):
    name: str  # stable spec string, e.g. "anthropic:claude-opus-5-5@low"
    model: str

    def complete_json(self, *, system: str, user: str, schema: dict, schema_name: str, max_tokens: int) -> LLMResult: ...


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic JSON schema -> the strict subset accepted by structured-output APIs.

    Inlines $refs, makes every property required, forbids extra keys and drops keywords
    (title/default/min/max) that some providers reject. Range checks are re-applied by
    Pydantic when we validate the response.
    """
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})
    drop = {"title", "default", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems"}

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            out: dict[str, Any] = {}
            for k, v in node.items():
                # `properties` keys are field names (which may legitimately be
                # "title", "default", ...), not schema keywords: never drop them.
                if k == "properties" and isinstance(v, dict):
                    out["properties"] = {pk: walk(pv) for pk, pv in v.items()}
                elif k in drop:
                    continue
                else:
                    out[k] = walk(v)
            if out.get("type") == "object" and "properties" in out:
                out["required"] = list(out["properties"].keys())
                out["additionalProperties"] = False
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(raw)
