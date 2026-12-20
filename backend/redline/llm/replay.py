"""Record/replay wrapper ("cassettes") for deterministic, free evals in CI.

`record` calls the real provider and saves each response under a hash of the exact
request. `replay` serves saved responses and fails loudly on a cache miss, so a prompt
change that isn't re-recorded can't silently pass CI.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from .base import LLMProvider, LLMResult, ProviderError


class CassetteMiss(ProviderError):
    pass


class ReplayProvider:
    def __init__(self, inner: LLMProvider | None, spec: str, model: str, cassette_dir: Path, mode: Literal["replay", "record", "auto"]):
        self.inner = inner
        self.name = spec
        self.model = model
        self.mode = mode
        self.dir = cassette_dir / spec.replace(":", "_").replace("@", "_").replace("/", "_")

    def _key(self, system: str, user: str, schema: dict, max_tokens: int) -> str:
        blob = json.dumps({"s": system, "u": user, "schema": schema, "m": max_tokens, "spec": self.name}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:24]

    def complete_json(self, *, system: str, user: str, schema: dict, schema_name: str, max_tokens: int) -> LLMResult:
        path = self.dir / f"{self._key(system, user, schema, max_tokens)}.json"
        if self.mode in ("replay", "auto") and path.exists():
            d = json.loads(path.read_text())
            return LLMResult(**d)
        if self.mode == "replay" or self.inner is None:
            raise CassetteMiss(
                f"No recorded response for {self.name} ({path.name}). Re-record with `make eval-record`."
            )
        res = self.inner.complete_json(system=system, user=user, schema=schema, schema_name=schema_name, max_tokens=max_tokens)
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "spec.txt").write_text(self.name)  # lets CI discover which models have recordings
        path.write_text(json.dumps(res.__dict__, indent=1))
        return res
