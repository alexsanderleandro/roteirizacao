"""Ponto de entrada da API Central (FastAPI): middlewares, handlers de erro e routers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import sentry_sdk
import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy.exc import IntegrityError

from app import __version__
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.observabilidade import configurar_sentry
from app.core.rate_limit import limiter
from app.core.versao_cliente import CABECALHO_VERSAO, abaixo_do_minimo, interpretar
from app.presentation import (
    admin,
    auth,
    entregas,
    geocode,
    health,
    motorista,
    painel,
    rotas,
    tenants,
)

settings = get_settings()
configure_logging(settings.log_level, json=settings.app_env != "dev")
configurar_sentry(settings.sentry_dsn, settings.app_env)
log = get_logger(__name__)

#: Cabecalho correlacionando um erro no desktop/mobile com a entrada de log
#: correspondente na API — sem isso, um chamado de suporte so tem "deu erro" e
#: um horario aproximado para caçar no log.
CABECALHO_REQUEST_ID = "X-Request-Id"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    log.info("api.startup", env=settings.app_env, version=__version__)
    yield
    log.info("api.shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Roteirizacao — API Central",
        version=__version__,
        description="Unico ponto de escrita no banco central. REST + WebSocket, JWT.",
        lifespan=lifespan,
    )

    app.state.limiter = limiter

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Registrado antes do request-id: o Starlette poe o ultimo middleware por
    # fora, entao o 426 daqui tambem sai com o X-Request-Id.
    @app.middleware("http")
    async def versao_cliente_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Anota a versao do app nos logs/Sentry e recusa versao abaixo da minima."""
        lida = interpretar(request.headers.get(CABECALHO_VERSAO))
        if lida is None:  # sem cabecalho (curl, health check, app antigo): segue
            return await call_next(request)

        nome_app, versao = lida
        texto_versao = ".".join(map(str, versao))
        structlog.contextvars.bind_contextvars(app=nome_app, app_versao=texto_versao)
        sentry_sdk.set_tag("app_versao", f"{nome_app}/{texto_versao}")

        minimo = {
            "desktop": settings.versao_minima_desktop,
            "mobile": settings.versao_minima_mobile,
        }.get(nome_app, "")
        if abaixo_do_minimo(versao, minimo):
            log.warning("api.versao_recusada", minimo=minimo)
            return JSONResponse(
                status_code=426,
                content={
                    "detail": (
                        f"Esta versao do aplicativo ({texto_versao}) nao e mais aceita. "
                        f"Atualize para a {minimo} ou mais nova."
                    )
                },
            )
        return await call_next(request)

    @app.middleware("http")
    async def request_id_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Gera (ou repassa) um id por requisicao e o amarra a todo log emitido nela."""
        request_id = request.headers.get(CABECALHO_REQUEST_ID) or uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        # O mesmo id no evento do Sentry: o codigo que o usuario le na tela
        # ("Erro interno. Codigo: ...") acha o traceback direto.
        sentry_sdk.set_tag("request_id", request_id)
        response = await call_next(request)
        response.headers[CABECALHO_REQUEST_ID] = request_id
        return response

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(_request: Request, exc: IntegrityError) -> JSONResponse:
        """Violacao de constraint (unicidade, FK) sem tratamento especifico no router.

        Cai aqui, por exemplo, quando duas requisicoes concorrentes escapam da
        janela de retry que ``repositories.py`` ja cobre para tenant/rota — raro,
        mas precisa de resposta limpa, nao um 500 com stack trace do driver.
        """
        request_id = structlog.contextvars.get_contextvars().get("request_id", "")
        log.error("api.integrity_error", erro=str(exc.orig or exc))
        return JSONResponse(
            status_code=409,
            content={
                "detail": "Conflito de dados — o registro pode ja existir.",
                "request_id": request_id,
            },
            # ServerErrorMiddleware/ExceptionMiddleware ficam por fora do
            # middleware de request-id (main.py so consegue por o cabecalho numa
            # resposta que retorna normalmente) — repetido aqui para o cabecalho
            # existir tambem quando a rota estoura excecao.
            headers={CABECALHO_REQUEST_ID: request_id},
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, _exc: RateLimitExceeded) -> JSONResponse:
        """Excesso de tentativas num endpoint de autenticacao (ver ``core/rate_limit.py``)."""
        request_id = structlog.contextvars.get_contextvars().get("request_id", "")
        log.warning("api.rate_limit", path=request.url.path)
        return JSONResponse(
            status_code=429,
            content={
                "detail": "Muitas tentativas seguidas. Aguarde um minuto e tente de novo.",
                "request_id": request_id,
            },
            headers={CABECALHO_REQUEST_ID: request_id, "Retry-After": "60"},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        """Rede de seguranca: qualquer excecao que nenhum router previu.

        ``HTTPException`` (404, 401, 403, 422 de validacao) tem handler proprio
        mais especifico e nao passa por aqui — isto so pega o inesperado, para
        nunca vazar stack trace nem mensagem de driver para quem chamou.
        """
        request_id = structlog.contextvars.get_contextvars().get("request_id", "")
        log.error("api.erro_nao_tratado", erro=str(exc), tipo=type(exc).__name__, exc_info=True)
        # Este handler "trata" a excecao (devolve 500 limpo); sem a chamada
        # explicita o Sentry poderia nao ve-la. Sem DSN configurado e no-op.
        sentry_sdk.capture_exception(exc)
        return JSONResponse(
            status_code=500,
            content={"detail": f"Erro interno. Codigo: {request_id}", "request_id": request_id},
            headers={CABECALHO_REQUEST_ID: request_id},
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(rotas.router)
    app.include_router(entregas.router)
    app.include_router(geocode.router)
    app.include_router(tenants.router)
    app.include_router(motorista.router)
    app.include_router(painel.router)
    app.include_router(admin.router)

    return app


app = create_app()
