"""Point d'entrée de l'API VETSCOPE AI."""
from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import Depends, FastAPI, HTTPException, Request
from sqlalchemy.orm import Session
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .config import get_settings
from .db import SessionLocal, get_db
from .deps import get_current_user
from .maintenance import purge_expired
from .models import User
from .settings_store import get_setting
from .referential import TECHNIQUES, ensure_referential
from .routers import admin, analyses, auth, expert, files, library

log = logging.getLogger("vetscope")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


class SecurityMiddleware(BaseHTTPMiddleware):
    """En-têtes de sécurité + protection CSRF.

    Les requêtes qui modifient des données doivent porter l'en-tête
    `X-Requested-With: vetscope` : un site tiers ne peut pas l'ajouter à une
    requête intersite sans autorisation CORS explicite."""

    async def dispatch(self, request: Request, call_next):
        if (request.method in UNSAFE and request.url.path.startswith("/api/")
                and request.headers.get("x-requested-with") != "vetscope"
                and not request.headers.get("authorization")):
            return JSONResponse({"detail": "Requête refusée (protection CSRF)."}, status_code=403)
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        frame_from = get_settings().frame_ancestors.strip() or "'none'"
        if frame_from == "'none'":
            h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        h.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            f"script-src 'self'; connect-src 'self'; frame-ancestors {frame_from}; "
            "base-uri 'self'",
        )
        if get_settings().cookie_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


async def _maintenance_loop():
    while True:
        try:
            with SessionLocal() as db:
                purge_expired(db)
        except Exception:  # pragma: no cover
            log.exception("Échec de la tâche de maintenance")
        await asyncio.sleep(3600)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        ensure_referential(db)
    task = asyncio.create_task(_maintenance_loop()) if get_settings().env != "test" else None
    yield
    if task:
        task.cancel()


settings = get_settings()
app = FastAPI(
    title="VETSCOPE AI — API",
    version="1.0.0",
    description="Plateforme d'aide à l'identification microscopique en médecine vétérinaire. "
                "Les résultats sont une aide à l'identification, jamais un diagnostic.",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)
app.add_middleware(SecurityMiddleware)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    fields = {}
    for e in exc.errors():
        loc = [str(x) for x in e.get("loc", []) if x not in ("body", "query", "path")]
        name = loc[-1] if loc else "form"
        msg = e.get("msg", "Valeur invalide")
        if e.get("type") == "missing":
            msg = "Champ obligatoire."
        fields[name] = msg
    return JSONResponse(status_code=422, content={"detail": {"message": "Certains champs sont invalides.",
                                                              "fields": fields}})


for r in (auth.router, library.router, analyses.router, expert.router, admin.router, files.router):
    app.include_router(r)


@app.get("/api/health", tags=["Système"])
def health():
    return {"status": "ok"}


@app.get("/api/reference/techniques", tags=["Bibliothèque"])
def techniques(_: User = Depends(get_current_user)):
    return TECHNIQUES


@app.get("/api/reference/limits", tags=["Bibliothèque"])
def limits(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    """Limites d'import et options utiles à l'interface (sans données sensibles)."""
    keys = ("max_file_mb", "max_images_per_analysis", "min_image_side_px", "expert_review_enabled",
            "registration_open")
    return {k: get_setting(db, k) for k in keys}


@app.get("/api/public/config", tags=["Système"])
def public_config(db: Session = Depends(get_db)):
    return {"registration_open": bool(get_setting(db, "registration_open"))}


# ------------------------------------------------- interface web (build Vite)
dist = settings.frontend_dist
if dist.exists():

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404)
        target = (dist / full_path).resolve()
        if full_path and target.is_file() and dist.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(dist / "index.html")
