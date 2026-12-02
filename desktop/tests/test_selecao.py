"""Fluxo de selecao: empresas -> transportador -> cargas.

Roda contra ``DemoErpRepository`` (sem banco), para funcionar no CI.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.application.models import (
    AuthenticatedUser,
    CargaRef,
    CompanyRef,
    ErpConnectionRef,
    LoginSession,
)
from app.application.selecao import SelecaoError, SelecaoState, SelecaoUseCase
from app.infrastructure.erp.demo import DemoErpRepository

_EMPRESAS_BANCO = [
    CompanyRef(code="1", name="(01) Matriz"),
    CompanyRef(code="3", name="(02) Filial 01"),
    CompanyRef(code="2", name="(03) Filial 02"),
]


class FakeAuthProvider:
    """So precisa responder ``companies()`` para o caso de uso."""

    def __init__(self, empresas: list[CompanyRef] | None = None) -> None:
        self._empresas = _EMPRESAS_BANCO if empresas is None else empresas

    def companies(self) -> list[CompanyRef]:
        return list(self._empresas)


def _sessao(*autorizadas: int) -> LoginSession:
    return LoginSession(
        user=AuthenticatedUser(
            code=1,
            login="alex",
            name="Alex",
            empresas_autorizadas=frozenset(autorizadas),
        ),
        connection=ErpConnectionRef(
            login_id="137",
            database_type="SQLSERVER",
            server="CEOSOFT-SERV1",
            database="PEDREIRA",
        ),
    )


def _use_case(auth: FakeAuthProvider | None = None) -> SelecaoUseCase:
    return SelecaoUseCase(auth or FakeAuthProvider(), DemoErpRepository())


def _estado(*empresas: CompanyRef, data: date | None = None) -> SelecaoState:
    return SelecaoState(
        empresas=list(empresas),
        data=data or DemoErpRepository.DATA_COM_CARGAS,
    )


# ------------------------------------------------------------------ empresas


def test_empresas_respeitam_empresas_autorizado() -> None:
    permitidas = _use_case().empresas_disponiveis(_sessao(1, 3))
    assert [e.code for e in permitidas] == ["1", "3"]


def test_usuario_sem_empresa_liberada_recebe_erro_explicativo() -> None:
    """Melhor um erro que aponte o cadastro do ERP do que uma tela vazia."""
    with pytest.raises(SelecaoError, match="EmpresasAutorizado"):
        _use_case().empresas_disponiveis(_sessao())


def test_empresa_autorizada_que_nao_existe_no_banco_e_ignorada() -> None:
    """Base real tem usuario liberado na empresa 16, inexistente em Empresas."""
    permitidas = _use_case().empresas_disponiveis(_sessao(1, 16))
    assert [e.code for e in permitidas] == ["1"]


# ------------------------------------------------------- codigos do estado


def test_codigos_empresas_converte_e_ignora_lixo() -> None:
    estado = _estado(CompanyRef(code="1", name="A"), CompanyRef(code="X", name="Torta"))
    assert estado.codigos_empresas == [1]


# ------------------------------------------------------------ transportador


def test_transportadores_sao_os_com_carga_na_data() -> None:
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    ts = _use_case().transportadores_disponiveis(estado)
    assert [t.placa for t in ts] == ["LUX7043"]


def test_transportadores_mudam_com_a_empresa_marcada() -> None:
    estado = _estado(CompanyRef(code="3", name="Filial 01"))
    ts = _use_case().transportadores_disponiveis(estado)
    assert [t.placa for t in ts] == ["KZM1D34"]


def test_transportadores_vazio_em_data_sem_carga() -> None:
    estado = _estado(CompanyRef(code="1", name="Matriz"), data=date(2020, 1, 1))
    assert _use_case().transportadores_disponiveis(estado) == []


def test_sem_empresa_marcada_nao_consulta_transportador() -> None:
    with pytest.raises(SelecaoError, match="empresa"):
        _use_case().transportadores_disponiveis(_estado())


# -------------------------------------------------------------------- cargas


def test_cargas_restritas_ao_transportador() -> None:
    uc = _use_case()
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    estado.transportador = uc.transportadores_disponiveis(estado)[0]

    cargas = uc.cargas_disponiveis(estado)

    assert [c.cod_carga for c in cargas] == [26070005, 126070001]
    assert {c.placa for c in cargas} == {"LUX7043"}


def test_transportador_e_obrigatorio_para_listar_cargas() -> None:
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    with pytest.raises(SelecaoError, match="transportador"):
        _use_case().cargas_disponiveis(estado)


def test_carga_sem_notas_aparece_na_lista() -> None:
    """Caso real do ERP: peso preenchido e TotalNotas=0. A tela precisa mostrar."""
    uc = _use_case()
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    estado.transportador = uc.transportadores_disponiveis(estado)[0]

    vazias = [c for c in uc.cargas_disponiveis(estado) if c.total_notas == 0]

    assert [c.cod_carga for c in vazias] == [126070001]


def test_trocar_empresas_invalida_transportador() -> None:
    uc = _use_case()
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    estado.transportador = uc.transportadores_disponiveis(estado)[0]

    estado.empresas = [CompanyRef(code="3", name="Filial 01")]
    estado.limpar_a_partir_de_empresas()

    assert estado.transportador is None


def test_trocar_empresas_invalida_carga() -> None:
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    estado.carga = CargaRef(cod_empresa=1, cod_carga=10, placa="ABC1D23")

    estado.limpar_a_partir_de_empresas()

    assert estado.carga is None


def test_empresa_da_carga_e_a_dona_da_carga_nao_a_primeira_marcada() -> None:
    """Com varias empresas marcadas, a rota vai para o tenant da empresa da carga."""
    matriz = CompanyRef(code="1", name="Matriz")
    filial = CompanyRef(code=" 3 ", name="Filial 01")
    estado = _estado(matriz, filial)
    estado.carga = CargaRef(cod_empresa=3, cod_carga=10, placa="ABC1D23")

    assert estado.empresa_da_carga() is filial


def test_empresa_da_carga_exige_carga() -> None:
    estado = _estado(CompanyRef(code="1", name="Matriz"))

    with pytest.raises(SelecaoError, match="Nenhuma carga"):
        estado.empresa_da_carga()


def test_empresa_da_carga_fora_das_marcadas_e_erro() -> None:
    estado = _estado(CompanyRef(code="1", name="Matriz"))
    estado.carga = CargaRef(cod_empresa=9, cod_carga=10, placa="ABC1D23")

    with pytest.raises(SelecaoError, match="empresa 9"):
        estado.empresa_da_carga()
