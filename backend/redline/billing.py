"""Usage metering for Meterline (usage-based billing).

Events are written to the `usage_events` outbox *in the same transaction* as the work
they bill for, then flushed to Meterline by the worker. Each event id doubles as the
idempotency key, so retries never double-bill.

Assumed Meterline ingest contract (align when Meterline's API is final):

    POST {MeterlineURL}/v1/events
    Authorization: Bearer <api key>
    Idempotency-Key: <batch id>
    {"events": [{"id", "customer_id", "metric", "quantity", "timestamp", "properties"}]}
    -> 202 {"accepted": n}
"""

from __future__ import annotations

import hashlib
import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import UsageEvent, Workspace, now

log = logging.getLogger(__name__)

METRICS = {
    "comparisons": "Comparisons run",
    "pages_processed": "PDF pages parsed",
    "llm_input_tokens": "LLM input tokens",
    "llm_output_tokens": "LLM output tokens",
    "llm_cost_usd": "LLM cost passed through (USD)",
    "questions_asked": "Ask (RAG) questions",
}


def record(db: Session, workspace_id: str, metric: str, quantity: float, **properties) -> None:
    if quantity:
        db.add(UsageEvent(workspace_id=workspace_id, metric=metric, quantity=quantity, properties=properties))


def flush(db: Session, limit: int = 200) -> int:
    """Send unsent events to Meterline. Returns the number delivered."""
    s = get_settings()
    if not s.meterline_url:
        return 0
    events = db.scalars(
        select(UsageEvent).where(UsageEvent.sent_at.is_(None), UsageEvent.attempts < 10).order_by(UsageEvent.occurred_at).limit(limit)
    ).all()
    if not events:
        return 0
    customers = {w.id: w.billing_customer_id or w.id for w in db.scalars(select(Workspace))}
    body = {
        "events": [
            {
                "id": e.id,
                "customer_id": customers.get(e.workspace_id, e.workspace_id),
                "metric": e.metric,
                "quantity": e.quantity,
                "timestamp": e.occurred_at.isoformat(),
                "properties": e.properties,
            }
            for e in events
        ]
    }
    batch_key = hashlib.sha256("".join(e.id for e in events).encode()).hexdigest()[:32]
    try:
        r = httpx.post(
            f"{s.meterline_url.rstrip('/')}/v1/events",
            json=body,
            headers={"Authorization": f"Bearer {s.meterline_api_key or ''}", "Idempotency-Key": batch_key},
            timeout=10,
        )
        r.raise_for_status()
    except httpx.HTTPError as e:
        for ev in events:
            ev.attempts += 1
            ev.last_error = str(e)[:500]
        db.commit()
        log.warning("meterline flush failed: %s", e)
        return 0
    ts = now()
    for ev in events:
        ev.sent_at = ts
        ev.attempts += 1
    db.commit()
    return len(events)
