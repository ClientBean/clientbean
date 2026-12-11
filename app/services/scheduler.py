"""Keeps 24/7 hunts going for as long as the app is running, on this computer or on a server."""
import logging
import threading
import time

from app.core.database import SessionLocal
from app.models.entities import DiscoveryRun
from app.services import discovery, inbox, notify

logger = logging.getLogger(__name__)
_stop = threading.Event()


def resume_interrupted() -> None:
    """After a crash or reboot, pick up the hunts that were in progress."""
    with SessionLocal() as db:
        for (run_id,) in db.query(DiscoveryRun.id).filter(DiscoveryRun.status == "running").all():
            logger.info("resuming hunt %s after a restart", run_id)
            discovery.launch_campaign_background(db, run_id)


def tick() -> list[int]:
    started = []
    with SessionLocal() as db:
        due = db.query(DiscoveryRun.id).filter(
            DiscoveryRun.continuous.is_(True), DiscoveryRun.status.in_(("completed", "failed")),
            DiscoveryRun.next_run_at.isnot(None), DiscoveryRun.next_run_at <= discovery.utcnow()).all()
        for (run_id,) in due:
            try:
                discovery.launch_campaign_background(db, run_id)
                started.append(run_id)
            except ValueError:
                pass
    return started


_inbox_at = -600.0


def _errands() -> None:
    global _inbox_at
    try:
        with SessionLocal() as db:
            notify.morning_if_due(db)
            if time.monotonic() - _inbox_at > 600:
                _inbox_at = time.monotonic()
                inbox.check(db)
    except Exception:
        logger.exception("errands failed")


def _loop() -> None:
    try:
        resume_interrupted()
    except Exception:
        logger.exception("resume failed")
    errands = None
    while not _stop.wait(20):
        try:
            tick()
        except Exception:
            logger.exception("scheduler tick failed")
        # Network errands get their own thread, so a slow inbox never holds up a hunt.
        if not errands or not errands.is_alive():
            errands = threading.Thread(target=_errands, name="errands", daemon=True)
            errands.start()


def start() -> None:
    _stop.clear()
    threading.Thread(target=_loop, name="scheduler", daemon=True).start()


def stop() -> None:
    _stop.set()
    discovery.shutdown()
