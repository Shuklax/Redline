"""Worker process: `python -m redline.worker`. Run as many replicas as you like."""

from __future__ import annotations

import logging
import signal
import time

from . import billing
from .db import get_sessionmaker, init_db
from .jobs import process_one

log = logging.getLogger("redline.worker")
_stop = False


def _handle(sig, _frame):  # noqa: ANN001
    global _stop
    _stop = True
    log.info("received signal %s, finishing current job", sig)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    init_db()
    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    last_flush = 0.0
    log.info("worker started")
    while not _stop:
        busy = process_one()
        if time.monotonic() - last_flush > 15:
            with get_sessionmaker()() as db:
                sent = billing.flush(db)
                if sent:
                    log.info("flushed %d usage events to Meterline", sent)
            last_flush = time.monotonic()
        if not busy:
            time.sleep(1.0)


if __name__ == "__main__":
    main()
