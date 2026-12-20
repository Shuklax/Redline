"""Model spec strings -> providers/classifiers.

    heuristic                              offline rule-based baseline
    anthropic:claude-opus-5-5[@effort]     Claude via the Anthropic SDK
    openai:gpt-5-mini[@effort]             OpenAI or any OpenAI-compatible endpoint
    replay:<spec>                          serve recorded responses (CI)
    record:<spec>                          call the model and record responses
"""

from __future__ import annotations

import os
from pathlib import Path

from ..config import BACKEND_DIR, get_settings
from .base import LLMProvider

CASSETTE_DIR = BACKEND_DIR / "evals" / "cassettes"


def parse_spec(spec: str) -> tuple[str, str, str | None]:
    vendor, _, rest = spec.partition(":")
    model, _, effort = rest.partition("@")
    return vendor, model, effort or None


KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}


def missing_key(spec: str) -> str | None:
    """Name of the env var a spec needs but doesn't have, or None if it can run."""
    if spec == "heuristic" or spec.startswith("replay:"):
        return None
    if spec.startswith(("record:", "auto:")):
        spec = spec.split(":", 1)[1]
    key = KEY_ENV.get(parse_spec(spec)[0])
    return key if key and not os.environ.get(key) else None


def get_provider(spec: str, cassette_dir: Path = CASSETTE_DIR) -> LLMProvider:
    if spec.startswith(("replay:", "record:", "auto:")):
        mode, inner_spec = spec.split(":", 1)
        from .replay import ReplayProvider

        _, model, _ = parse_spec(inner_spec)
        inner = None if mode == "replay" else get_provider(inner_spec)
        return ReplayProvider(inner, inner_spec, model, cassette_dir, mode)  # type: ignore[arg-type]
    vendor, model, effort = parse_spec(spec)
    if vendor == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(model, effort)
    if vendor == "openai":
        from .openai_provider import OpenAIProvider

        return OpenAIProvider(model, effort)
    raise ValueError(f"Unknown model spec: {spec!r}")


def get_classifier(spec: str):
    from ..analysis.classifier import HeuristicClassifier, LLMClassifier

    if spec == "heuristic":
        return HeuristicClassifier()
    s = get_settings()
    return LLMClassifier(
        get_provider(spec), batch_size=s.llm_batch_size, max_retries=s.llm_max_retries, concurrency=s.llm_concurrency
    )
