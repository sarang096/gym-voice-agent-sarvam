import threading
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, PlainTextResponse

from . import errors, logs, updates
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
app.include_router(updates.router)
app.add_exception_handler(RequestValidationError, errors.wrong_input)


@app.middleware("http")
async def safety_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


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


# The website (web/, built with "npm run build"). Registered last, so the API always wins.
WEB = Path(__file__).resolve().parent.parent / "web" / "dist"
NOT_PAGES = ("api", "tools", "webhooks", "health", "docs", "openapi.json")


@app.get("/{path:path}", include_in_schema=False)
def website(path: str):
    """Every page of the website is index.html; the browser shows the right one.
    The page holds no data: it signs in with Supabase and then calls /api."""
    if path.split("/", 1)[0] in NOT_PAGES:
        raise HTTPException(404, "There's nothing at this address.")
    if not (WEB / "index.html").is_file():
        return PlainTextResponse("The website isn't built yet. Run: cd web && npm install && npm run build", 503)
    file = (WEB / path).resolve()
    if path and file.is_file() and file.is_relative_to(WEB):
        # Vite puts a hash in every file name under assets/, so those never change
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "public, max-age=3600"
        return FileResponse(file, headers={"Cache-Control": cache})
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
