"""Run with: python -m app.dispatch_worker (separate container/process)."""
import logging
import signal
import socket
import os
from threading import Event
from pathlib import Path
from tempfile import gettempdir

from app.config import settings
from app.database import SessionLocal
from app.dispatch_monitoring import record_heartbeat
from app.dispatch_engine import DispatchSweep, dispatch_tick

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("vexa.dispatch_worker")
stop_event = Event()


def main():
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    sweep = DispatchSweep()
    heartbeat = Path(gettempdir()) / "vexa-dispatch-worker.heartbeat"
    heartbeat.unlink(missing_ok=True)
    logger.info("Dispatch worker started; poll=%.1fs timeout=%ds", settings.dispatch_poll_interval_seconds,
                settings.dispatch_search_timeout_seconds)
    worker_id = f"{socket.gethostname()[:100]}:{os.getpid()}"
    while not stop_event.is_set():
        healthy = False
        try:
            with SessionLocal() as db:
                result = dispatch_tick(db, sweep=sweep)
                healthy = result.get("failed", 0) == 0
                if result["started"] or result["offered"] or result["no_driver_found"] or not healthy:
                    logger.info("Dispatch tick %s", result)
        except Exception:
            logger.exception("Dispatch worker tick failed")
        try:
            # Separate transaction: heartbeat persistence cannot commit business changes.
            with SessionLocal() as health_db:
                record_heartbeat(health_db, worker_id, healthy)
            if healthy:
                heartbeat.touch()
            else:
                heartbeat.unlink(missing_ok=True)
        except Exception:
            heartbeat.unlink(missing_ok=True)
            logger.exception("Failed to record dispatch worker heartbeat")
        stop_event.wait(settings.dispatch_poll_interval_seconds)
    logger.info("Dispatch worker stopped")


if __name__ == "__main__":
    main()
