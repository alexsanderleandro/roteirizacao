"""Ponto de entrada da API Central (FastAPI).

Fase 0: app, CORS, logging e healthcheck. Os routers de dominio (auth, rotas,
entregas, websocket) entram na Fase 1.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.presentation import health

settings = get_settings()
configure_logging(settings.log_level)
log = get_logger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Roteirizacao — API Central",
        version=__version__,
        description="Unico ponto de escrita no banco central. REST + WebSocket, JWT.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)

    @app.on_event("startup")
    async def _startup() -> None:
        log.info("api.startup", env=settings.app_env, version=__version__)

    return app


app = create_app()
