"""Provider-independent structured calls: schema validation + semantic checks + retries.

Structured-output modes guarantee JSON *shape*. They can't guarantee that ids refer to
real hunks or that quotes exist in the source. Those checks happen here, and failures are
fed back to the model for a corrected answer.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..llm.base import LLMProvider, ProviderRefusal, ProviderTruncated, strict_json_schema
from ..schemas import Usage

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


@dataclass
class StructuredResult[T: BaseModel]:
    value: T | None
    usage: Usage
    errors: list[str] = field(default_factory=list)  # remaining semantic errors after retries
    raw: str = ""


def structured_call[T: BaseModel](
    provider: LLMProvider,
    *,
    system: str,
    user: str,
    output: type[T],
    check: Callable[[T], list[str]],
    max_retries: int = 2,
    max_tokens: int = 16000,
) -> StructuredResult[T]:
    schema = strict_json_schema(output)
    usage = Usage()
    prompt = user
    best: T | None = None
    best_errors: list[str] = ["no response"]
    raw = ""
    for attempt in range(max_retries + 1):
        try:
            res = provider.complete_json(
                system=system, user=prompt, schema=schema, schema_name=output.__name__, max_tokens=max_tokens
            )
        except ProviderTruncated:
            usage.retries += 1
            max_tokens = min(max_tokens * 2, 64000)
            continue
        except ProviderRefusal as e:
            usage.refusals += 1
            log.warning("provider %s refused: %s", provider.name, e)
            return StructuredResult(best, usage, [f"refusal: {e}"], raw)
        usage = usage.add(
            Usage(
                calls=1,
                input_tokens=res.input_tokens,
                output_tokens=res.output_tokens,
                cost_usd=res.cost_usd,
                latency_ms=res.latency_ms,
            )
        )
        raw = res.text
        try:
            value = output.model_validate(json.loads(res.text))
            errors = check(value)
        except (json.JSONDecodeError, ValidationError) as e:
            value, errors = None, [f"Response was not valid JSON for the schema: {str(e)[:500]}"]
        if value is not None and (best is None or len(errors) < len(best_errors)):
            best, best_errors = value, errors
        if not errors:
            return StructuredResult(value, usage, [], raw)
        usage.validation_failures += 1
        if attempt < max_retries:
            usage.retries += 1
            feedback = "\n".join(f"- {e}" for e in errors[:20])
            prompt = (
                f"{user}\n\nYour previous answer failed validation:\n{feedback}\n"
                "Return the complete corrected JSON for all hunks. Quotes must be copied exactly from the passages."
            )
    return StructuredResult(best, usage, best_errors, raw)
