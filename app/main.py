import threading
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from . import logs
from .config import settings
from .dispatcher import run_worker
from .models import Heartbeat, SessionLocal, utcnow
from .routes import hooks, owner, tools

logs.setup()
logs.refuse_bad_config()


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop = threading.Event()
    worker = threading.Thread(target=run_worker, args=(stop,), daemon=True)
    if settings.run_worker_in_api:
        worker.start()
    yield
    stop.set()
    if worker.is_alive():
        worker.join(timeout=25)


live = settings.environment == "production"
app = FastAPI(title="Gym retention agent", lifespan=lifespan,
              docs_url=None if live else "/docs", redoc_url=None, openapi_url=None if live else "/openapi.json")
app.include_router(owner)
app.include_router(tools)
app.include_router(hooks)


DASHBOARD = Path(__file__).parent / "static" / "dashboard.html"


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/dashboard")


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    """The page holds no data. It asks for the admin key and sends it with each request."""
    return FileResponse(DASHBOARD)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/health/ready")
def ready():
    """Point your uptime monitor here. Fails if the database or the worker is down."""
    try:
        with SessionLocal() as db:
            beat = db.get(Heartbeat, "worker")
    except Exception:
        raise HTTPException(503, "database unreachable")
    if not beat or utcnow() - beat.at > timedelta(minutes=5):
        raise HTTPException(503, "worker is not running")
    return {"ok": True, "dry_run": settings.dry_run, "outbound_enabled": settings.outbound_enabled}
