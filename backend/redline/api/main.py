from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .. import __version__
from ..config import BACKEND_DIR, get_settings
from ..db import init_db
from ..llm.prompts import PROMPT_VERSION
from ..llm.registry import missing_key, parse_spec
from .routes_auth import router as auth_router
from .routes_comparisons import router as comparisons_router
from .routes_workspaces import router as workspaces_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if get_settings().inline_jobs:
        from ..jobs import drain_inline

        drain_inline()  # pick up anything queued before a restart
    yield


app = FastAPI(title="Redline API", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
for r in (auth_router, workspaces_router, comparisons_router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__, "prompt_version": PROMPT_VERSION}


@app.get("/api/models")
def models():
    s = get_settings()
    out = []
    for spec in s.allowed_model_list:
        vendor, model, effort = parse_spec(spec) if spec != "heuristic" else ("heuristic", "heuristic", None)
        out.append({"spec": spec, "vendor": vendor, "model": model, "effort": effort,
                    "available": missing_key(spec) is None, "default": spec == s.default_model})
    return out


@app.get("/api/evals/latest")
def eval_report():
    path = BACKEND_DIR / "evals" / "reports" / "latest.json"
    if not path.exists():
        raise HTTPException(404, "No eval report yet. Run `make eval`.")
    return json.loads(path.read_text())
