"""Cria e autentica o cliente da API Central, uma vez por sessão.

Usado por qualquer página que precise falar com a API (geocodificação, gravação
da rota). Fica fora das páginas para não duplicar a lógica de autenticação em
cada uma.
"""

from __future__ import annotations

from app.application.selecao import SelecaoState
from app.core.config import get_settings
from app.domain.client import RoteirizacaoApiClient


def obter_cliente_autenticado(
    cliente_atual: RoteirizacaoApiClient | None, state: SelecaoState
) -> RoteirizacaoApiClient:
    """Devolve um cliente pronto para uso, criando/autenticando se preciso.

    A estação se autentica por chave de aplicação (``APP_API_KEY``); a pessoa
    continua validada no ERP. Ver ``domain/client.py`` para o porquê.
    """
    settings = get_settings()
    cliente = cliente_atual or RoteirizacaoApiClient(settings.api_base_url, settings.app_api_key)
    if not cliente.autenticado:
        sessao = state.session
        cliente.autenticar(
            estacao=_identificador_estacao(state),
            usuario=sessao.user.login if sessao else "",
        )
    return cliente


def nome_operador(state: SelecaoState) -> str:
    sessao = state.session
    return sessao.user.name if sessao else ""


def _identificador_estacao(state: SelecaoState) -> str:
    """``servidor/banco`` — o mesmo par usado como ``banco_ref`` do tenant."""
    sessao = state.session
    if sessao is None:
        return ""
    return f"{sessao.connection.server}/{sessao.connection.database}"


__all__ = ["nome_operador", "obter_cliente_autenticado"]
