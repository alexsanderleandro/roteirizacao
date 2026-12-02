"""Etapa 7 — fecha a rota: resolve o tenant, grava no Neon e gera o PDF.

Última etapa do assistente. ``MontagemPage.validar()`` já devolve o
``ResumoRota`` pronto; esta página só transforma isso num payload, chama a API
e produz o manifesto — nada de regra de negócio nova aqui.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)

from app.application.models import TransportadorRef
from app.application.paradas import ResumoRota
from app.application.rota_final import montar_rota_para_gravar
from app.application.selecao import SelecaoState
from app.core.config import get_settings
from app.domain.client import ApiError, RotaGravada, RoteirizacaoApiClient
from app.infrastructure.pdf.generator import ManifestoPdfGenerator
from app.presentation.cliente_api import nome_operador, obter_cliente_autenticado
from app.presentation.pages.base import INVALIDO, PaginaAssistente


class FechamentoPage(PaginaAssistente):
    """Emite ``avancou`` quando o operador inicia uma rota nova."""

    def __init__(self, state: SelecaoState, parent: QWidget | None = None) -> None:
        super().__init__("Fechar rota", texto_avancar="Nova rota", parent=parent)
        self._state = state
        self._cliente: RoteirizacaoApiClient | None = None
        self._resumo: ResumoRota | None = None
        self._rota_gravada: RotaGravada | None = None
        self._caminho_pdf: Path | None = None

        self.rotulo_resumo = QLabel("")
        self.rotulo_resumo.setWordWrap(True)
        self.corpo.addWidget(self.rotulo_resumo)

        self.botao_gravar = QPushButton("Confirmar e gravar")
        self.botao_gravar.clicked.connect(self._confirmar_e_gravar)
        self.corpo.addLayout(_centralizado(self.botao_gravar))

        self.rotulo_resultado = QLabel("")
        self.rotulo_resultado.setWordWrap(True)
        self.corpo.addWidget(self.rotulo_resultado)

        acoes = QHBoxLayout()
        self.botao_abrir_pdf = QPushButton("Abrir PDF")
        self.botao_abrir_pdf.setEnabled(False)
        self.botao_abrir_pdf.clicked.connect(self._abrir_pdf)
        acoes.addWidget(self.botao_abrir_pdf)
        # Manifesto perdido ou motorista trocado: o codigo antigo deixa de valer.
        self.botao_novo_codigo = QPushButton("Novo código do motorista")
        self.botao_novo_codigo.setEnabled(False)
        self.botao_novo_codigo.clicked.connect(self._pedir_novo_codigo)
        acoes.addWidget(self.botao_novo_codigo)
        self.corpo.addLayout(acoes)

        self.corpo.addStretch(1)

        # Só faz sentido avançar ("Nova rota") depois de gravar com sucesso.
        self.botao_avancar.setEnabled(False)

    # ------------------------------------------------------------- ciclo

    def definir_resumo(self, resumo: ResumoRota) -> None:
        self._resumo = resumo
        self._rota_gravada = None
        self._caminho_pdf = None
        self.botao_gravar.setEnabled(True)
        self.botao_avancar.setEnabled(False)
        self.botao_abrir_pdf.setEnabled(False)
        self.botao_novo_codigo.setEnabled(False)
        self.rotulo_resultado.setText("")

    def ao_entrar(self) -> None:
        resumo = self._resumo
        transportador = self._state.transportador
        if resumo is None or transportador is None:
            self.erro("Nenhuma rota montada para fechar.")
            return

        pesos = f"{resumo.peso_rota:,.0f} kg".replace(",", ".")
        aviso_fora = (
            f" — {len(resumo.bloqueadas)} parada(s) ficam de fora por NFe pendente."
            if resumo.bloqueadas
            else "."
        )
        self.rotulo_resumo.setText(
            f"<b>{transportador.rotulo}</b><br>"
            f"{len(resumo.liberadas)} paradas liberadas, {pesos}{aviso_fora}<br><br>"
            "Ao confirmar, a rota é gravada no banco central e o manifesto em "
            "PDF é gerado para o motorista."
        )
        self.limpar_mensagem()

    # -------------------------------------------------------------- gravar

    def _confirmar_e_gravar(self) -> None:
        resumo = self._resumo
        transportador = self._state.transportador
        if resumo is None or transportador is None or not resumo.pode_gerar:
            self.erro("Não há rota válida para gravar.")
            return

        self.executar(
            lambda: self._gravar(resumo, transportador),
            self._gravado_com_sucesso,
            mensagem="Gravando a rota no banco central...",
            ao_falhar=self._falha_ao_gravar,
        )

    def _gravar(self, resumo: ResumoRota, transportador: TransportadorRef) -> RotaGravada:
        """Roda fora da thread da interface: resolve o tenant e grava a rota."""
        self._cliente = obter_cliente_autenticado(self._cliente, self._state)
        cliente = self._cliente

        sessao = self._state.session
        if sessao is None:
            raise ApiError("Sessão não disponível para gravar a rota.")
        empresa = self._state.empresa_da_carga()

        banco_ref = f"{sessao.connection.server}/{sessao.connection.database}"
        tenant_id = cliente.resolver_tenant(banco_ref, int(empresa.code), empresa.name)

        payload = montar_rota_para_gravar(
            tenant_id=tenant_id,
            resumo=resumo,
            transportador=transportador,
            data_abertura=self._state.data,
            estacao=banco_ref,
            usuario=nome_operador(self._state),
            raio_base_m=get_settings().geofence_tolerancia_m,
        )
        return cliente.criar_rota(payload)

    def _gravado_com_sucesso(self, rota: RotaGravada) -> None:
        self._rota_gravada = rota
        # Gravada e gravada: um segundo clique so reabriria o dialogo do PDF.
        self.botao_gravar.setEnabled(False)
        self.botao_novo_codigo.setEnabled(bool(rota.codigo_acesso))
        self.informacao(f"Rota {rota.codigo} gravada. Gerando o manifesto em PDF...")
        self._gerar_pdf(rota)

    def _falha_ao_gravar(self, exc: Exception) -> None:
        self.erro(f"Não foi possível gravar a rota: {exc}")

    # ---------------------------------------------------------------- pdf

    def _gerar_pdf(self, rota: RotaGravada) -> None:
        resumo = self._resumo
        transportador = self._state.transportador
        if resumo is None or transportador is None:
            return

        destino = self._escolher_destino(rota, transportador)
        if destino is None:
            self.informacao(f"Rota {rota.codigo} gravada. PDF não foi salvo (cancelado).")
            self.botao_avancar.setEnabled(True)
            return

        try:
            ManifestoPdfGenerator.gerar_manifesto(
                str(destino),
                rota.codigo,
                resumo,
                transportador,
                self._state.data,
                acesso=(rota.codigo_acesso, rota.acesso_expira_em) if rota.codigo_acesso else None,
            )
        except OSError as exc:
            self.erro(f"Rota {rota.codigo} gravada, mas o PDF falhou: {exc}")
            self.botao_avancar.setEnabled(True)
            return

        self._caminho_pdf = destino
        self.botao_abrir_pdf.setEnabled(True)
        self.botao_avancar.setEnabled(True)
        codigo = (
            f"<br>Código do motorista: <b>{rota.codigo_acesso}</b> (também no QR do manifesto)."
            if rota.codigo_acesso
            else ""
        )
        self.rotulo_resultado.setText(
            f"<b>Rota {rota.codigo}</b> gravada com sucesso — placa {rota.placa_veiculo}, "
            f"status {rota.status}.{codigo}<br>Manifesto salvo em: {destino}"
        )
        self.informacao("")

    def _escolher_destino(self, rota: RotaGravada, transportador: TransportadorRef) -> Path | None:
        pasta_padrao = Path(get_settings().pdf_output_dir).expanduser()
        pasta_padrao.mkdir(parents=True, exist_ok=True)

        nome_sugerido = (
            f"Rota_{rota.codigo}_{transportador.placa}_{self._state.data.strftime('%Y-%m-%d')}.pdf"
        )
        caminho, _filtro = QFileDialog.getSaveFileName(
            self, "Salvar manifesto", str(pasta_padrao / nome_sugerido), "PDF (*.pdf)"
        )
        return Path(caminho) if caminho else None

    # ------------------------------------------------------- novo codigo

    def _pedir_novo_codigo(self) -> None:
        rota = self._rota_gravada
        if rota is None:
            return
        resposta = QMessageBox.question(
            self,
            "Novo código do motorista",
            "O código atual deixa de valer, e os celulares que entraram com ele são "
            "desconectados. O manifesto precisa ser salvo de novo com o QR novo.\n\n"
            "Gerar um código novo?",
        )
        if resposta != QMessageBox.StandardButton.Yes:
            return
        self.executar(
            lambda: self._gerar_codigo(rota),
            self._codigo_gerado,
            mensagem="Gerando um código novo...",
        )

    def _gerar_codigo(self, rota: RotaGravada) -> RotaGravada:
        self._cliente = obter_cliente_autenticado(self._cliente, self._state)
        codigo, expira_em = self._cliente.gerar_novo_acesso(rota.id)
        return replace(rota, codigo_acesso=codigo, acesso_expira_em=expira_em)

    def _codigo_gerado(self, rota: RotaGravada) -> None:
        self._rota_gravada = rota
        self.informacao(f"Novo código: {rota.codigo_acesso}. Salve o manifesto atualizado.")
        self._gerar_pdf(rota)

    def _abrir_pdf(self) -> None:
        if self._caminho_pdf is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._caminho_pdf)))

    # ------------------------------------------------------------ avancar

    def validar(self):
        if self._rota_gravada is None:
            self.erro("Confirme e grave a rota antes de continuar.")
            return INVALIDO
        return None  # sinaliza "iniciar nova rota" para a janela principal


def _centralizado(widget: QWidget) -> QHBoxLayout:
    linha = QHBoxLayout()
    linha.addStretch(1)
    linha.addWidget(widget)
    linha.addStretch(1)
    return linha


__all__ = ["FechamentoPage"]
