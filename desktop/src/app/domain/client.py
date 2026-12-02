"""Cliente da API Central.

Sincrono de proposito: as telas chamam por ``PaginaAssistente.executar()``, que
ja roda fora da thread da interface. Um cliente async exigiria um laco de eventos
paralelo ao do Qt sem nenhum ganho.

A pessoa e autenticada no **ERP do cliente**; a API nao alcanca os bancos
on-premise e portanto nao tem como reproduzir essa verificacao. Entao cada
instalacao apresenta uma chave (``APP_API_KEY``) e recebe um JWT de estacao.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app import __version__
from app.application.paradas import Parada
from app.application.rota_final import RotaParaGravar

#: Geocodificar 20 paradas novas leva ~20 s: o Nominatim aceita 1 req/s e a API
#: respeita esse limite. Do cache e instantaneo.
TIMEOUT_GEOCODE_S = 180.0
TIMEOUT_PADRAO_S = 30.0

#: Toda chamada diz de qual versao vem: aparece no log/Sentry da API, que pode
#: recusar (426) uma versao velha demais quando o contrato mudar.
CABECALHO_VERSAO = {"X-App-Version": f"desktop/{__version__}"}


class ApiError(RuntimeError):
    """Falha ao falar com a API, com mensagem pronta para a tela."""


@dataclass(frozen=True)
class RotaGravada:
    """O que a API devolve depois de criar a rota — o essencial para a tela final."""

    id: str
    codigo: int
    placa_veiculo: str
    status: str
    #: Codigo do QR do manifesto ("K7M2Q-9XDTA"): o motorista entra na rota com ele.
    codigo_acesso: str = ""
    #: ISO 8601; ate quando o codigo vale.
    acesso_expira_em: str = ""


@dataclass(frozen=True)
class Coordenada:
    """Resultado da geocodificacao de uma parada."""

    hash_endereco: str
    latitude: float | None
    longitude: float | None
    #: EXATO | RUA | CEP | MUNICIPIO | MANUAL | FALHOU
    accuracy: str
    provider: str = ""
    do_cache: bool = False
    utilizavel: bool = False


class RoteirizacaoApiClient:
    """Fala com a API Central. Guarda o token da sessao em memoria."""

    def __init__(self, base_url: str, api_key: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._token: str | None = None
        # Guardados para poder reautenticar sozinho quando o token expirar no
        # meio do expediente (ver ``_requisitar``) sem pedir esses dados de novo
        # a quem chamou.
        self._estacao: str = ""
        self._usuario: str = ""

    # ------------------------------------------------------------- auth

    def autenticar(self, estacao: str = "", usuario: str = "") -> None:
        """Troca a chave da instalacao por um JWT de estacao."""
        if not self._api_key:
            raise ApiError(
                "APP_API_KEY nao configurada no .env do Desktop. "
                "Sem ela nao e possivel geocodificar."
            )
        self._estacao = estacao
        self._usuario = usuario
        corpo = self._post(
            "/auth/estacao",
            {"chave": self._api_key, "estacao": estacao, "usuario": usuario},
            autenticado=False,
        )
        self._token = corpo["access_token"]

    @property
    def autenticado(self) -> bool:
        return self._token is not None

    # --------------------------------------------------------- geocode

    def geocodificar(self, paradas: list[Parada]) -> list[Coordenada]:
        """Resolve as coordenadas das paradas, na mesma ordem recebida."""
        if not paradas:
            return []

        enderecos = [
            {
                "endereco": p.entregas[0].endereco,
                "numero": p.entregas[0].numero_end,
                "bairro": p.entregas[0].bairro,
                "cidade": p.entregas[0].cidade,
                "uf": p.entregas[0].uf,
                "cep": p.entregas[0].cep,
            }
            for p in paradas
        ]
        corpo = self._post("/geocode", {"enderecos": enderecos}, timeout=TIMEOUT_GEOCODE_S)
        return [_para_coordenada(r) for r in corpo["resultados"]]

    def ajustar_pino(self, hash_endereco: str, latitude: float, longitude: float) -> Coordenada:
        """Grava o pino que o operador arrastou. Vale para todas as rotas futuras."""
        corpo = self._patch(
            f"/geocode/{hash_endereco}", {"latitude": latitude, "longitude": longitude}
        )
        return _para_coordenada(corpo)

    # ---------------------------------------------------------- tenant/rota

    def resolver_tenant(self, banco_ref: str, cod_empresa: int, nome_empresa: str = "") -> str:
        """Devolve o tenant_id para (banco_ref, cod_empresa), criando se preciso."""
        corpo = self._post(
            "/tenants/resolver",
            {"banco_ref": banco_ref, "cod_empresa": cod_empresa, "nome_empresa": nome_empresa},
        )
        return corpo["id"]

    def criar_rota(self, rota: RotaParaGravar) -> RotaGravada:
        """Grava a rota e suas entregas. Nasce ROTA_GERADA — sem rascunho no Neon.

        ``idempotency_key`` viaja junto: se a resposta se perder num timeout e
        esta chamada for repetida com o mesmo ``RotaParaGravar``, a API devolve
        a rota ja gravada em vez de duplicar.
        """
        corpo = self._post(
            "/rotas",
            {
                "tenant_id": rota.tenant_id,
                "placa_veiculo": rota.placa_veiculo,
                "transportador_nome": rota.transportador_nome,
                "data_abertura": rota.data_abertura.isoformat(),
                "criado_por_nome": rota.criado_por_nome,
                "estacao": rota.estacao,
                "idempotency_key": rota.idempotency_key,
                "raio_base_m": rota.raio_base_m,
                "entregas": rota.entregas,
            },
        )
        acesso = corpo.get("acesso") or {}
        return RotaGravada(
            id=corpo["id"],
            codigo=corpo["codigo"],
            placa_veiculo=corpo["placa_veiculo"],
            status=corpo["status"],
            codigo_acesso=acesso.get("codigo", ""),
            acesso_expira_em=acesso.get("expira_em", ""),
        )

    def gerar_novo_acesso(self, rota_id: str) -> tuple[str, str]:
        """Codigo novo para o QR; o anterior e os aparelhos que entraram com ele param.

        Devolve ``(codigo, expira_em)``.
        """
        corpo = self._post(f"/rotas/{rota_id}/acesso", {})
        return corpo["codigo"], corpo["expira_em"]

    # ---------------------------------------------------------- http

    def _post(
        self, caminho: str, dados: dict, *, autenticado: bool = True, timeout: float | None = None
    ):
        return self._requisitar("POST", caminho, dados, autenticado, timeout)

    def _patch(self, caminho: str, dados: dict):
        return self._requisitar("PATCH", caminho, dados, True, None)

    def _requisitar(
        self,
        metodo: str,
        caminho: str,
        dados: dict,
        autenticado: bool,
        timeout: float | None,
        *,
        _retentativa: bool = False,
    ):
        cabecalhos = dict(CABECALHO_VERSAO)
        if autenticado:
            if self._token is None:
                raise ApiError("Sessao com a API nao iniciada.")
            cabecalhos["Authorization"] = f"Bearer {self._token}"

        try:
            resposta = httpx.request(
                metodo,
                f"{self._base_url}{caminho}",
                json=dados,
                headers=cabecalhos,
                timeout=timeout or TIMEOUT_PADRAO_S,
            )
        except httpx.ConnectError as exc:
            raise ApiError(
                f"API Central inacessivel em {self._base_url}. Verifique se o servico esta no ar."
            ) from exc
        except httpx.TimeoutException as exc:
            raise ApiError(
                "A API demorou demais para responder. Ela pode estar iniciando "
                "(leva cerca de 1 minuto depois de um tempo parada) ou geocodificando "
                "muitos enderecos novos (1 por segundo). Tente de novo em instantes."
            ) from exc

        # Token expirado no meio do expediente (1h de validade — ver
        # ``ACCESS_TOKEN_EXPIRE_MINUTES``): reautentica com a mesma chave uma
        # unica vez e repete a chamada, em vez de estourar um erro que faria o
        # operador achar que a instalacao perdeu acesso. So faz sentido quando a
        # chamada original ja usava um token (evita loop se o proprio
        # ``/auth/estacao`` devolver 401 por chave errada).
        if resposta.status_code == 401 and autenticado and not _retentativa:
            self.autenticar(self._estacao, self._usuario)
            return self._requisitar(metodo, caminho, dados, autenticado, timeout, _retentativa=True)

        if resposta.status_code >= 400:
            raise ApiError(_mensagem_de_erro(resposta))
        return resposta.json()


def _para_coordenada(dados: dict) -> Coordenada:
    return Coordenada(
        hash_endereco=dados["hash_endereco"],
        latitude=dados.get("latitude"),
        longitude=dados.get("longitude"),
        accuracy=dados.get("accuracy", "FALHOU"),
        provider=dados.get("provider", ""),
        do_cache=bool(dados.get("do_cache")),
        utilizavel=bool(dados.get("utilizavel")),
    )


def _mensagem_de_erro(resposta: httpx.Response) -> str:
    if resposta.status_code in (401, 403):
        return (
            "A API recusou a chave desta instalacao (APP_API_KEY): ela pode ter sido "
            "revogada ou digitada errada. Peca uma chave nova ao suporte."
        )
    try:
        detalhe = resposta.json().get("detail")
    except ValueError:
        detalhe = None
    if resposta.status_code == 426 and detalhe:
        return str(detalhe)  # "Atualize para a X ou mais nova" — ja vem pronta da API
    return f"API respondeu {resposta.status_code}: {detalhe or resposta.text[:120]}"


__all__ = ["ApiError", "Coordenada", "RoteirizacaoApiClient", "RotaGravada"]
