"""Fluxo de selecao do Desktop: base -> login -> empresas -> transportador -> cargas.

As paginas da interface ficam burras de proposito: montam widgets e chamam este
modulo. Toda a regra (quais empresas o usuario pode ver, o que e obrigatorio, qual
data vale) mora aqui, onde da para testar sem GUI e sem banco — mesmo padrao do
``LoginUseCase``. Foi o que permitiu trocar Kivy por PySide6 sem alterar um teste
sequer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

from app.application.empresas import filtrar_empresas_autorizadas
from app.application.models import CargaRef, CompanyRef, LoginSession, TransportadorRef
from app.application.paradas import Parada, agrupar_por_endereco


class SelecaoError(ValueError):
    """Erro de selecao pronto para a UI exibir."""


@runtime_checkable
class IErpSelecaoDataSource(Protocol):
    """Consultas do ERP usadas pelo fluxo de selecao (read-only)."""

    def listar_transportadores_com_carga(
        self, empresas: list[int], data: date
    ) -> list[TransportadorRef]: ...

    def listar_cargas_disponiveis(
        self, data: date, empresas: list[int], placa_transportador: str | None = None
    ) -> list[CargaRef]: ...

    def listar_entregas_por_carga(self, cod_empresa: int, cod_carga: int) -> list: ...


@dataclass
class SelecaoState:
    """Estado do assistente, compartilhado entre as telas.

    A ``data`` nasce em hoje e e usada por duas telas: filtra quais
    transportadores tem carga e, depois, quais cargas aparecem. O operador troca
    a data na tela de cargas; se o transportador escolhido nao tiver carga na nova
    data, a lista vem vazia e ele volta para trocar de transportador.
    """

    session: LoginSession | None = None
    empresas: list[CompanyRef] = field(default_factory=list)
    transportador: TransportadorRef | None = None
    data: date = field(default_factory=date.today)
    #: Carga escolhida na tela de cargas — uma rota e sempre uma carga.
    carga: CargaRef | None = None

    @property
    def codigos_empresas(self) -> list[int]:
        """Codigos das empresas marcadas, prontos para o ``IN`` das queries."""
        codigos: list[int] = []
        for empresa in self.empresas:
            try:
                codigos.append(int(str(empresa.code).strip()))
            except ValueError:
                continue
        return codigos

    def limpar_a_partir_de_empresas(self) -> None:
        """Trocar as empresas invalida transportador (e, por tabela, as cargas)."""
        self.transportador = None
        self.carga = None

    def empresa_da_carga(self) -> CompanyRef:
        """Empresa dona da carga escolhida — e ela que define o tenant da rota.

        Nao e ``empresas[0]``: com varias empresas marcadas, a carga pode ser de
        qualquer uma delas, e a rota iria parar no tenant da primeira da lista.
        """
        if self.carga is None:
            raise SelecaoError("Nenhuma carga selecionada.")
        for empresa in self.empresas:
            try:
                codigo = int(str(empresa.code).strip())
            except ValueError:
                continue
            if codigo == self.carga.cod_empresa:
                return empresa
        raise SelecaoError(
            f"A empresa {self.carga.cod_empresa} da carga {self.carga.cod_carga} "
            "nao esta entre as empresas marcadas."
        )


class SelecaoUseCase:
    """Orquestra as consultas de cada etapa e as validacoes para avancar."""

    def __init__(self, auth_provider, erp: IErpSelecaoDataSource) -> None:
        self._auth = auth_provider
        self._erp = erp

    def empresas_disponiveis(self, session: LoginSession) -> list[CompanyRef]:
        """Empresas do banco cruzadas com ``Usuarios.EmpresasAutorizado``.

        Levanta ``SelecaoError`` quando o usuario nao tem nenhuma empresa liberada:
        e diferente de "o banco nao tem empresas", e o operador precisa saber que o
        caso e de cadastro no ERP, nao falha do app.
        """
        todas = self._auth.companies()
        permitidas = filtrar_empresas_autorizadas(todas, session.user.empresas_autorizadas)
        if not permitidas:
            raise SelecaoError(
                f"O usuario {session.user.name} nao tem empresa liberada em "
                "Usuarios.EmpresasAutorizado. Ajuste o cadastro no ERP."
            )
        return permitidas

    def transportadores_disponiveis(self, state: SelecaoState) -> list[TransportadorRef]:
        """Transportadores com carga aberta nas empresas marcadas, na data do estado."""
        self._exigir_empresas(state)
        return self._erp.listar_transportadores_com_carga(state.codigos_empresas, state.data)

    def cargas_disponiveis(self, state: SelecaoState) -> list[CargaRef]:
        """Cargas da data, restritas ao transportador escolhido."""
        self._exigir_empresas(state)
        if state.transportador is None:
            raise SelecaoError("Selecione um transportador.")
        return self._erp.listar_cargas_disponiveis(
            state.data,
            state.codigos_empresas,
            placa_transportador=state.transportador.placa,
        )

    def paradas_da_carga(self, carga: CargaRef) -> list[Parada]:
        """Notas da carga agrupadas em paradas — uma por endereco."""
        entregas = self._erp.listar_entregas_por_carga(carga.cod_empresa, carga.cod_carga)
        return agrupar_por_endereco(entregas)

    @staticmethod
    def _exigir_empresas(state: SelecaoState) -> None:
        if not state.codigos_empresas:
            raise SelecaoError("Marque pelo menos uma empresa.")


__all__ = [
    "IErpSelecaoDataSource",
    "SelecaoError",
    "SelecaoState",
    "SelecaoUseCase",
]
