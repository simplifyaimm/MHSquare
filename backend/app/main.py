from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.workers.tasks  # noqa: F401  (registers pipeline dispatch)
from app.api import auth, covers, health, media, projects, settings_llm, shorts, shots, style
from app.core.bootstrap import ensure_admin_user
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.logging import setup_logging
from app.kidsniche import api as kids_api
from app.kidsniche import api_pipeline as kids_pipeline_api
from app.kidsniche import media as kids_media
from app.storystudio import api as story_api


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    with get_sessionmaker()() as db:
        ensure_admin_user(db)
        from app.services.style import ensure_seeded

        ensure_seeded(db)
    import threading

    from app.llm.client import sync_key_models

    threading.Thread(target=sync_key_models, daemon=True).start()  # LiteLLM may still be starting
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="mhsquare API",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.env == "development" else None,
        openapi_url="/api/openapi.json" if settings.env == "development" else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.ui_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )
    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(auth.router)
    api.include_router(settings_llm.router)
    api.include_router(projects.router)
    api.include_router(media.router)
    api.include_router(shots.router)
    api.include_router(style.router)
    api.include_router(covers.router)
    api.include_router(shorts.router)
    api.include_router(kids_api.router)  # Kids Studio (separate module)
    api.include_router(kids_pipeline_api.router)
    api.include_router(kids_media.router)  # signed links only, no session needed (like /media)
    api.include_router(story_api.router)  # Story Studio (separate module)
    api.include_router(story_api.media_router)
    app.include_router(api)
    return app


app = create_app()
