"""The whole app on one port: the dashboard at /, the API at /api."""
import argparse
import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, PlainTextResponse

from app.core.config import BASE_DIR
from app.main import app as api
from app.services import scheduler

DASHBOARD = BASE_DIR / "dashboard"


@asynccontextmanager
async def lifespan(_app):
    scheduler.start()
    yield
    scheduler.stop()


server = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# Refuse other hostnames, so a hostile web page cannot reach this app through DNS rebinding.
server.add_middleware(TrustedHostMiddleware, allowed_hosts=[
    "localhost", "127.0.0.1", *filter(None, os.environ.get("CLIENTBEAN_ALLOWED_HOSTS", "").split(","))])
server.mount("/api", api)


@server.get("/{path:path}")
def dashboard(path: str):
    root = DASHBOARD.resolve()
    target = (root / path).resolve()
    if path and target.is_file() and target.is_relative_to(root):
        hashed = path.startswith("assets/")
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable" if hashed else "no-cache"})
    index = root / "index.html"
    if not index.is_file():
        return PlainTextResponse("The dashboard has not been built. Run: npm run build", status_code=503)
    return FileResponse(index, headers={"Cache-Control": "no-cache", "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff"})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4747)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs can contain keys
    uvicorn.run(server, host=args.host, port=args.port, log_level="warning", timeout_graceful_shutdown=4)


if __name__ == "__main__":
    main()
