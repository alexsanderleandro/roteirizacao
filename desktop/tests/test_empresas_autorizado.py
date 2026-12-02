"""Parse e filtro de ``Usuarios.EmpresasAutorizado``.

Os casos com marcacao "base real" foram coletados do PEDREIRA na Fase 2.
"""

from __future__ import annotations

import pytest

from app.application.empresas import filtrar_empresas_autorizadas, parse_empresas_autorizado
from app.application.models import CompanyRef


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        # --- formatos vindos da base real ---
        (",1,3,4,9,10,", {1, 3, 4, 9, 10}),
        (",14,", {14}),
        (",1,9,", {1, 9}),
        (",1,3,2,4,5,9,7,8,10,12,6,13,14,15,", {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15}),
        (
            ",1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,17,",
            {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17},
        ),
        # --- "nenhuma empresa": a base grava uma virgula sozinha ---
        (",", set()),
        ("", set()),
        (None, set()),
        (",,,", set()),
        # --- tolerancia a cadastro torto ---
        ("1, 2,3", {1, 2, 3}),  # espacos depois da virgula
        ("  ,  7  ,  8  ,  ", {7, 8}),
        (",1,,3,", {1, 3}),  # delimitador duplicado no meio
        ("1,2,2,1", {1, 2}),  # repetidos colapsam
        (",1,ABC,3,", {1, 3}),  # lixo nao numerico e descartado
        ("ABC", set()),
        ("7", {7}),  # sem delimitador nenhum
    ],
)
def test_parse_empresas_autorizado(valor: str | None, esperado: set[int]) -> None:
    assert parse_empresas_autorizado(valor) == frozenset(esperado)


def test_parse_ignora_ordem() -> None:
    """A base nao grava ordenado; o resultado e um conjunto, sem ordem."""
    assert parse_empresas_autorizado(",3,1,2,") == parse_empresas_autorizado(",1,2,3,")


# ---------------------------------------------------------------- filtro


def _empresas(*codigos: str) -> list[CompanyRef]:
    return [CompanyRef(code=c, name=f"Empresa {c}") for c in codigos]


def test_filtro_acesso_parcial() -> None:
    todas = _empresas("1", "2", "3", "4")
    permitidas = filtrar_empresas_autorizadas(todas, parse_empresas_autorizado(",1,3,"))
    assert [e.code for e in permitidas] == ["1", "3"]


def test_filtro_sem_autorizacao_devolve_vazio() -> None:
    """Usuario com ',' nao ve empresa nenhuma — nunca todas."""
    todas = _empresas("1", "2", "3")
    assert filtrar_empresas_autorizadas(todas, parse_empresas_autorizado(",")) == []


def test_filtro_preserva_ordem_do_banco() -> None:
    """A ordenacao e a do SELECT (por NomeEmpresa), nao a do EmpresasAutorizado."""
    todas = _empresas("3", "1", "2")
    permitidas = filtrar_empresas_autorizadas(todas, parse_empresas_autorizado(",1,2,3,"))
    assert [e.code for e in permitidas] == ["3", "1", "2"]


def test_filtro_ignora_codigo_inexistente_no_banco() -> None:
    """Base real tem usuario autorizado na empresa 16, que nao existe em Empresas."""
    todas = _empresas("1", "2")
    permitidas = filtrar_empresas_autorizadas(todas, parse_empresas_autorizado(",1,16,"))
    assert [e.code for e in permitidas] == ["1"]


def test_filtro_ignora_codigo_nao_numerico_do_banco() -> None:
    todas = [CompanyRef(code="X", name="Torta"), *_empresas("2")]
    permitidas = filtrar_empresas_autorizadas(todas, parse_empresas_autorizado(",2,"))
    assert [e.code for e in permitidas] == ["2"]
