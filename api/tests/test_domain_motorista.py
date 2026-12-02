"""Regras puras do app do motorista (Etapa 3)."""

from __future__ import annotations

import datetime
import uuid

import pytest

from app.domain import motorista as m
from app.domain.enums import MotivoOcorrencia as Mo
from app.domain.enums import StatusEntrega as S

# --------------------------------------------------------------- codigo de acesso


def test_codigo_e_deterministico_por_acesso() -> None:
    """Reenvio idempotente de POST /rotas precisa devolver o mesmo codigo."""
    acesso = uuid.uuid4()
    assert m.codigo_do_acesso("segredo", acesso) == m.codigo_do_acesso("segredo", acesso)


def test_codigos_diferem_entre_acessos_e_segredos() -> None:
    acesso = uuid.uuid4()
    assert m.codigo_do_acesso("segredo", acesso) != m.codigo_do_acesso("segredo", uuid.uuid4())
    assert m.codigo_do_acesso("segredo", acesso) != m.codigo_do_acesso("outro", acesso)


def test_codigo_usa_so_o_alfabeto_sem_letras_confusas() -> None:
    for _ in range(200):
        codigo = m.codigo_do_acesso("s", uuid.uuid4())
        assert len(codigo) == m.TAMANHO_CODIGO
        assert set(codigo) <= set(m.ALFABETO)
        assert not set(codigo) & set("ILOU")


@pytest.mark.parametrize(
    "digitado",
    ["K7M2Q-9XDTA", "k7m2q9xdta", " K7M2Q 9XDTA ", "RTZ:K7M2Q-9XDTA", "rtz:k7m2q-9xdta"],
)
def test_normaliza_qr_e_digitacao(digitado: str) -> None:
    assert m.normalizar_codigo(digitado) == "K7M2Q9XDTA"


def test_normalizacao_corrige_letras_que_parecem_numeros() -> None:
    assert m.normalizar_codigo("K7M2Q-9XDTO") == "K7M2Q9XDT0"
    assert m.normalizar_codigo("K7M2Q-9XDTI") == "K7M2Q9XDT1"


@pytest.mark.parametrize("invalido", ["", "K7M2Q", "K7M2Q-9XDTA-X", "K7M2Q-9XDT!", "UUUUU-UUUUU"])
def test_codigo_invalido_vira_none(invalido: str) -> None:
    assert m.normalizar_codigo(invalido) is None


def test_formatar_codigo() -> None:
    assert m.formatar_codigo("K7M2Q9XDTA") == "K7M2Q-9XDTA"


def test_acesso_expira_no_fim_do_segundo_dia_em_brasilia() -> None:
    expira = m.expiracao_do_acesso(datetime.date(2026, 10, 22))
    assert expira == datetime.datetime(2026, 10, 25, 2, 59, 59, tzinfo=datetime.UTC)


# --------------------------------------------------------------- raio e distancia


@pytest.mark.parametrize(
    ("precisao", "base", "esperado"),
    [
        ("MANUAL", 100, 100),
        ("EXATO", 80, 80),
        ("RUA", 100, 300),
        ("RUA", 400, 400),  # base maior que o minimo da rua prevalece
        ("CEP", 100, 1000),
        ("MUNICIPIO", 100, None),
        ("FALHOU", 100, None),
        (None, 100, None),
        ("QUALQUER", 100, None),
    ],
)
def test_raio_por_precisao(precisao: str | None, base: int, esperado: int | None) -> None:
    assert m.raio_por_precisao(precisao, base) == esperado


def test_distancia_conhecida() -> None:
    """Um minuto de latitude ~ 1.853 m."""
    assert m.distancia_m(-22.0, -43.0, -22.0 + 1 / 60, -43.0) == pytest.approx(1853, rel=0.01)


def test_fora_do_raio() -> None:
    alvo = (-22.8612, -43.2431)
    perto = (-22.8609, -43.2437)  # ~70 m
    assert m.fora_do_raio(*perto, *alvo, raio_m=100) is False
    assert m.fora_do_raio(*perto, *alvo, raio_m=50) is True
    assert m.fora_do_raio(None, None, *alvo, raio_m=100) is None
    assert m.fora_do_raio(*perto, *alvo, raio_m=None) is None


# --------------------------------------------------------------- telemetria


def _t(segundos: int) -> datetime.datetime:
    return datetime.datetime(2026, 10, 22, 13, 0, tzinfo=datetime.UTC) + datetime.timedelta(
        seconds=segundos
    )


def test_amostragem_guarda_um_ponto_por_janela() -> None:
    instantes = [_t(0), _t(10), _t(29), _t(30), _t(45), _t(61)]
    assert m.amostrar(instantes, None) == [0, 3, 5]


def test_amostragem_respeita_o_ultimo_gravado_e_a_ordem_recebida() -> None:
    instantes = [_t(90), _t(20), _t(40)]  # fora de ordem
    assert m.amostrar(instantes, ultimo_gravado=_t(0)) == [0, 2]


def test_lote_repetido_e_descartado() -> None:
    assert m.amostrar([_t(0), _t(30)], ultimo_gravado=_t(30)) == []


# --------------------------------------------------------------- ocorrencias


def test_todo_motivo_tem_regra() -> None:
    assert set(m.REGRAS_OCORRENCIA) == set(Mo)


@pytest.mark.parametrize(
    ("motivo", "atual", "esperado"),
    [
        (Mo.CLIENTE_AUSENTE, S.EM_ANDAMENTO, S.PENDENTE),
        (Mo.CLIENTE_AUSENTE, S.PENDENTE, S.PENDENTE),
        (Mo.ESTABELECIMENTO_FECHADO, S.EM_ANDAMENTO, S.PENDENTE),
        (Mo.RECUSADA, S.EM_ANDAMENTO, S.NAO_ENTREGUE),
        (Mo.ENDERECO_NAO_ENCONTRADO, S.PENDENTE, S.NAO_ENTREGUE),
        (Mo.AVARIA, S.EM_ANDAMENTO, S.NAO_ENTREGUE),
        (Mo.OUTRO, S.PENDENTE, S.NAO_ENTREGUE),
    ],
)
def test_status_apos_ocorrencia(motivo: Mo, atual: S, esperado: S) -> None:
    assert m.status_apos_ocorrencia(motivo, atual) == esperado


def test_avaria_exige_foto_e_outro_exige_observacao() -> None:
    assert m.REGRAS_OCORRENCIA[Mo.AVARIA].exige_foto
    assert m.REGRAS_OCORRENCIA[Mo.OUTRO].exige_observacao
