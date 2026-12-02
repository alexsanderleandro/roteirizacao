"""Cliente da API Central: reautentica sozinho quando o token expira.

Sem servidor real — ``httpx.request`` (funcao usada por ``RoteirizacaoApiClient``,
nao um ``httpx.Client`` instanciado) e substituido por um fake que simula a API.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from app.domain import client as client_module
from app.domain.client import ApiError, RoteirizacaoApiClient


@dataclass
class _RespostaFake:
    status_code: int
    _corpo: dict = field(default_factory=dict)

    def json(self) -> dict:
        return self._corpo


def test_token_expirado_reautentica_uma_vez_e_repete(monkeypatch: pytest.MonkeyPatch) -> None:
    """1h de validade (ver ACCESS_TOKEN_EXPIRE_MINUTES) nao pode travar o dia todo."""
    chamadas: list[tuple[str, str, str | None]] = []

    def fake_request(metodo, url, json, headers, timeout):
        chamadas.append((metodo, url, headers.get("Authorization")))
        if url.endswith("/auth/estacao"):
            # Primeira autenticacao emite o token "velho"; a reautenticacao
            # automatica (apos o 401 abaixo) emite o "novo".
            novo = sum(1 for _, u, _ in chamadas if u.endswith("/auth/estacao")) > 1
            token = "token-novo" if novo else "token-velho"
            return _RespostaFake(200, {"access_token": token, "token_type": "bearer"})
        if headers.get("Authorization") == "Bearer token-velho":
            return _RespostaFake(401, {"detail": "token expirado"})
        return _RespostaFake(200, {"id": "ok"})

    monkeypatch.setattr(client_module.httpx, "request", fake_request)

    cliente = RoteirizacaoApiClient("http://api", "chave")
    cliente.autenticar(estacao="PDV-01", usuario="alex")
    assert cliente._token == "token-velho"

    resultado = cliente._post("/algo", {})

    assert resultado == {"id": "ok"}
    assert cliente._token == "token-novo"
    autenticacoes = [u for _, u, _ in chamadas if u.endswith("/auth/estacao")]
    assert len(autenticacoes) == 2  # a inicial + a automatica apos o 401


def test_401_na_propria_autenticacao_nao_entra_em_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chave errada nao pode disparar reautenticacao contra ela mesma."""

    def fake_request(metodo, url, json, headers, timeout):
        return _RespostaFake(401, {"detail": "chave invalida"})

    monkeypatch.setattr(client_module.httpx, "request", fake_request)

    cliente = RoteirizacaoApiClient("http://api", "chave-errada")

    with pytest.raises(ApiError):
        cliente.autenticar(estacao="PDV-01")


def test_401_apos_retentativa_nao_insiste_de_novo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Se a reautenticacao nao resolver, falha limpo em vez de tentar para sempre."""
    chamadas = {"n": 0}

    def fake_request(metodo, url, json, headers, timeout):
        if url.endswith("/auth/estacao"):
            chamadas["n"] += 1
            return _RespostaFake(200, {"access_token": f"token-{chamadas['n']}"})
        return _RespostaFake(401, {"detail": "sempre expirado"})

    monkeypatch.setattr(client_module.httpx, "request", fake_request)

    cliente = RoteirizacaoApiClient("http://api", "chave")
    cliente.autenticar(estacao="PDV-01")

    with pytest.raises(ApiError):
        cliente._post("/algo", {})

    # Uma reautenticacao automatica, nao um loop infinito.
    assert chamadas["n"] == 2


def test_toda_chamada_informa_a_versao_do_desktop(monkeypatch: pytest.MonkeyPatch) -> None:
    """A API anota a versao no log/Sentry e pode recusar uma versao velha (426)."""
    from app import __version__

    versoes: list[str | None] = []

    def fake_request(metodo, url, json, headers, timeout):
        versoes.append(headers.get("X-App-Version"))
        return _RespostaFake(200, {"access_token": "t", "id": "ok"})

    monkeypatch.setattr(client_module.httpx, "request", fake_request)

    cliente = RoteirizacaoApiClient("http://api", "chave")
    cliente.autenticar(estacao="PDV-01")
    cliente._post("/algo", {})

    assert versoes == [f"desktop/{__version__}"] * 2


def test_versao_recusada_mostra_o_pedido_de_atualizacao(monkeypatch: pytest.MonkeyPatch) -> None:
    pedido = "Esta versao do aplicativo (0.1.0) nao e mais aceita. Atualize para a 0.2.0."

    def fake_request(metodo, url, json, headers, timeout):
        return _RespostaFake(426, {"detail": pedido})

    monkeypatch.setattr(client_module.httpx, "request", fake_request)

    with pytest.raises(ApiError, match="Atualize para a 0.2.0"):
        RoteirizacaoApiClient("http://api", "chave").autenticar(estacao="PDV-01")


def test_criar_rota_devolve_o_codigo_do_motorista(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import date

    from app.application.rota_final import RotaParaGravar

    enviados: list[dict] = []

    def fake_request(metodo, url, json, headers, timeout):
        if url.endswith("/auth/estacao"):
            return _RespostaFake(200, {"access_token": "t"})
        enviados.append(json)
        return _RespostaFake(
            201,
            {
                "id": "r1",
                "codigo": 42,
                "placa_veiculo": "ABC1D23",
                "status": "ROTA_GERADA",
                "acesso": {"codigo": "K7M2Q-9XDTA", "expira_em": "2026-10-25T02:59:59Z"},
            },
        )

    monkeypatch.setattr(client_module.httpx, "request", fake_request)
    cliente = RoteirizacaoApiClient("http://api", "chave")
    cliente.autenticar(estacao="PDV-01")

    rota = cliente.criar_rota(
        RotaParaGravar(
            tenant_id="t1",
            placa_veiculo="ABC1D23",
            transportador_nome="T",
            data_abertura=date(2026, 10, 22),
            criado_por_nome="alex",
            estacao="SRV/BANCO",
            idempotency_key="k",
            entregas=[],
            raio_base_m=150,
        )
    )

    assert rota.codigo_acesso == "K7M2Q-9XDTA"
    assert rota.acesso_expira_em == "2026-10-25T02:59:59Z"
    assert enviados[0]["raio_base_m"] == 150


def test_gerar_novo_acesso(monkeypatch: pytest.MonkeyPatch) -> None:
    urls: list[str] = []

    def fake_request(metodo, url, json, headers, timeout):
        urls.append(url)
        if url.endswith("/auth/estacao"):
            return _RespostaFake(200, {"access_token": "t"})
        return _RespostaFake(200, {"codigo": "ZZZZZ-11111", "expira_em": "2026-10-25T02:59:59Z"})

    monkeypatch.setattr(client_module.httpx, "request", fake_request)
    cliente = RoteirizacaoApiClient("http://api", "chave")
    cliente.autenticar(estacao="PDV-01")

    assert cliente.gerar_novo_acesso("r1") == ("ZZZZZ-11111", "2026-10-25T02:59:59Z")
    assert urls[-1] == "http://api/rotas/r1/acesso"
