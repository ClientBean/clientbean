from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.campaigns import router as campaigns_router
from app.api.companies import router as companies_router
from app.api.dashboard import router as dashboard_router
from app.api.demand import router as demand_router
from app.api.leads import router as leads_router
from app.api.outreach import router as outreach_router
from app.api.providers import router as providers_router
from app.api.research import router as research_router
from app.api.system import router as system_router
from app.core.config import VERSION, get_settings
from app.core.database import ensure_schema, test_db_connection

ensure_schema()

app = FastAPI(title="ClientBean API", description="Find clients for anything you sell", version=VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-OpenClaw-Token"],
)

for router in (auth_router, dashboard_router, campaigns_router, companies_router, demand_router, leads_router,
               research_router, outreach_router, providers_router, system_router):
    app.include_router(router)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.get("/")
def home():
    return {"message": "ClientBean API", "status": "online", "version": VERSION}


@app.get("/health")
def health():
    try:
        test_db_connection()
        return {"app": "clientbean", "api": "healthy", "database": "connected", "version": VERSION}
    except Exception:
        raise HTTPException(status_code=503, detail="Database connection failed")
