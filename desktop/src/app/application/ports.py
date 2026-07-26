"""Ports (interfaces) que a aplicacao depende — implementadas na infraestrutura.

Mantem a regra de negocio desacoplada do .key, do cslogin.xml, do ERP e da API.
Os metodos serao definidos nas Fases 2-5; aqui ficam os contratos minimos.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.application.models import CompanyRef, LicenseStatus, LoginSession


@runtime_checkable
class ILicenseValidator(Protocol):
    """Valida a licenca .key existente (ADR-09). Permite futura validacao online."""

    def validate(self) -> LicenseStatus: ...

    def is_valid(self) -> bool: ...


@runtime_checkable
class IAuthProvider(Protocol):
    """Login via cslogin.xml + validacao no ERP (Usuarios)."""

    def authenticate(
        self, login: str, senha: str, company: CompanyRef | None = None
    ) -> LoginSession | None: ...

    def companies(self) -> list[CompanyRef]: ...


@runtime_checkable
class IErpDataSource(Protocol):
    """Leitura read-only do ERP (SQL Server/PostgreSQL) por banco + empresa."""

    def ping(self) -> bool: ...
