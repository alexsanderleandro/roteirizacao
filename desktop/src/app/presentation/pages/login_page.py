"""Etapa 2 — login no ERP da base escolhida.

A página não fala com o ERP diretamente: monta o ``LoginUseCase`` (licença + auth
provider) e delega, de modo que a validação da licença e dos campos obrigatórios
fique num único lugar, coberto por ``tests/test_login_use_case.py``.

O login vai para uma thread: ele executa uma stored procedure num SQL Server
remoto e é a operação mais lenta do assistente.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFormLayout, QLineEdit, QWidget

from app.application.login import LoginCommand, LoginError, LoginUseCase
from app.core.config import get_settings
from app.infrastructure.auth import CsLoginErpAuthProvider
from app.infrastructure.auth.cslogin import ConnectionEntry, load_last_login
from app.infrastructure.licensing import KeyFileLicenseValidator
from app.presentation.pages.base import INVALIDO, PaginaAssistente


class LoginPage(PaginaAssistente):
    """Emite ``avancou`` com a ``LoginSession`` autenticada."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Entrar", texto_avancar="Entrar", parent=parent)
        self.botao_voltar.setText("Trocar de base")

        self._settings = get_settings()
        self._conexao: ConnectionEntry | None = None
        self.auth_provider: CsLoginErpAuthProvider | None = None
        self._use_case: LoginUseCase | None = None

        formulario = QFormLayout()
        formulario.setContentsMargins(0, 12, 0, 0)
        formulario.setSpacing(10)

        self.campo_usuario = QLineEdit()
        self.campo_senha = QLineEdit()
        self.campo_senha.setEchoMode(QLineEdit.EchoMode.Password)
        formulario.addRow("&Usuário:", self.campo_usuario)
        formulario.addRow("&Senha:", self.campo_senha)

        self.corpo.addLayout(formulario)
        self.corpo.addStretch(1)

        # Enter em qualquer campo entra, como se espera de um formulário de login.
        self.campo_usuario.returnPressed.connect(self._ao_avancar)
        self.campo_senha.returnPressed.connect(self._ao_avancar)

    def definir_conexao(self, conexao: ConnectionEntry) -> None:
        """Prepara a página para a base escolhida na etapa anterior."""
        self._conexao = conexao
        self.auth_provider = CsLoginErpAuthProvider(conexao)
        self._use_case = LoginUseCase(
            KeyFileLicenseValidator(self._settings.license_key_path),
            self.auth_provider,
        )
        self.definir_subtitulo(f"{conexao.servidor} / {conexao.banco}")
        self.campo_usuario.setText(self._usuario_inicial())
        self.campo_senha.clear()
        self.limpar_mensagem()

    def ao_entrar(self) -> None:
        # Se já sabemos o usuário, o foco vai direto para a senha.
        campo = self.campo_senha if self.campo_usuario.text() else self.campo_usuario
        campo.setFocus()

    def _usuario_inicial(self) -> str:
        """Último usuário: preferência do login.json, senão o do cslogin.xml."""
        ultimo = load_last_login()
        if ultimo and ultimo.get("user"):
            return ultimo["user"]
        return self._conexao.ultimo_usuario if self._conexao else ""

    def _ao_avancar(self) -> None:
        """Autentica em thread; ``avancou`` só é emitido no sucesso."""
        if self._use_case is None:
            self.erro("Nenhuma base selecionada.")
            return

        comando = LoginCommand(username=self.campo_usuario.text(), password=self.campo_senha.text())
        self.executar(
            lambda: self._use_case.execute(comando),
            self._autenticado,
            mensagem="Validando credenciais no ERP...",
            ao_falhar=self._recusado,
        )

    def _autenticado(self, session) -> None:
        self.campo_senha.clear()
        self.avancou.emit(session)

    def _recusado(self, exc: Exception) -> None:
        # LoginError cobre licença inválida, campo vazio e credencial recusada;
        # qualquer outra coisa é falha de conexão e merece o texto cru.
        if isinstance(exc, LoginError):
            self.erro(str(exc))
        else:
            self.erro(f"Não foi possível conectar ao ERP: {exc}")
        self.campo_senha.setFocus()
        self.campo_senha.selectAll()

    def validar(self):
        return INVALIDO  # o avanço acontece no callback da thread


__all__ = ["LoginPage"]
