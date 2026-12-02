from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.application.login import LoginCommand, LoginError, LoginUseCase
from app.application.models import (
    AuthenticatedUser,
    CompanyRef,
    ErpConnectionRef,
    LicenseStatus,
    LoginSession,
)


@dataclass
class FakeLicenseValidator:
    valid: bool = True

    def validate(self) -> LicenseStatus:
        return LicenseStatus(self.valid, "ok" if self.valid else "Licenca invalida")

    def is_valid(self) -> bool:
        return self.valid


class FakeAuthProvider:
    def __init__(self, session: LoginSession | None) -> None:
        self.session = session
        self.calls: list[tuple[str, str, CompanyRef | None]] = []

    def authenticate(
        self, login: str, senha: str, company: CompanyRef | None = None
    ) -> LoginSession | None:
        self.calls.append((login, senha, company))
        return self.session

    def companies(self) -> list[CompanyRef]:
        return [CompanyRef("1", "Empresa 1")]


def _session(company: CompanyRef | None = None) -> LoginSession:
    return LoginSession(
        user=AuthenticatedUser(code=7, login="alex", name="Alex", is_manager=True),
        connection=ErpConnectionRef(
            login_id="1",
            database_type="MSSQL",
            server="SRV",
            database="ERP",
            default_company=company,
        ),
        company=company,
    )


def test_login_use_case_returns_session_when_license_and_credentials_are_valid() -> None:
    company = CompanyRef("2", "Empresa 2")
    auth = FakeAuthProvider(_session(company))
    use_case = LoginUseCase(FakeLicenseValidator(), auth)

    session = use_case.execute(LoginCommand(" alex ", "senha", company))

    assert session.user.login == "alex"
    assert session.company == company
    assert auth.calls == [("alex", "senha", company)]


def test_login_use_case_blocks_invalid_license_before_authentication() -> None:
    auth = FakeAuthProvider(_session())
    use_case = LoginUseCase(FakeLicenseValidator(valid=False), auth)

    with pytest.raises(LoginError, match="Licenca invalida"):
        use_case.execute(LoginCommand("alex", "senha"))

    assert auth.calls == []


def test_login_use_case_rejects_invalid_credentials() -> None:
    use_case = LoginUseCase(FakeLicenseValidator(), FakeAuthProvider(None))

    with pytest.raises(LoginError, match="Usuario ou senha invalidos"):
        use_case.execute(LoginCommand("alex", "senha"))
