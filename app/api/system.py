import time

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core import env_store
from app.core.config import VERSION
from app.core.database import get_db
from app.core.security import get_current_actor
from app.models.entities import DiscoveryRun
from app.services import discovery, llm, search

router = APIRouter(prefix="/system", tags=["System"], dependencies=[Depends(get_current_actor)])
_started = time.time()


@router.get("/status")
def status(db: Session = Depends(get_db)):
    always_on = db.query(DiscoveryRun).filter(DiscoveryRun.continuous.is_(True)).count()
    return {
        "version": VERSION, "uptime_seconds": int(time.time() - _started),
        # Set to "cloud" by the service file that `clientbean cloud deploy` installs.
        "runs_on": env_store.get("CLIENTBEAN_RUNS_ON", "local"),
        "running": len(discovery.active_ids()), "always_on_hunts": always_on,
        "ai_ready": llm.available(), "search_ready": bool(search.configured()),
    }
