"""Caso de uso de login do Desktop."""

from __future__ import annotations

from dataclasses import dataclass

from app.application.models import CompanyRef, LoginSession
from app.application.ports import IAuthProvider, ILicenseValidator


class LoginError(ValueError):
    """Erro esperado de login, pronto para ser exibido pela UI."""


@dataclass(frozen=True)
class LoginCommand:
    """Entrada do fluxo de login."""

    username: str
    password: str
    company: CompanyRef | None = None


class LoginUseCase:
    """Valida licenca local e credenciais no ERP antes de abrir a sessao."""

    def __init__(self, license_validator: ILicenseValidator, auth_provider: IAuthProvider) -> None:
        self._license_validator = license_validator
        self._auth_provider = auth_provider

    def execute(self, command: LoginCommand) -> LoginSession:
        username = command.username.strip()
        if not username:
            raise LoginError("Informe o usuario.")
        if not command.password:
            raise LoginError("Informe a senha.")

        license_status = self._license_validator.validate()
        if not license_status.valid:
            raise LoginError(license_status.message)

        session = self._auth_provider.authenticate(username, command.password, command.company)
        if session is None:
            raise LoginError("Usuario ou senha invalidos.")
        return session
