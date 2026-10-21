import pytest
from pydantic import ValidationError

from app.core.config import Settings

_URLS = {
    "DATABASE_URL": "postgresql://user:pass@localhost:5432/app",
    "MIGRATION_DATABASE_URL": "postgresql://user:pass@localhost:5432/app",
}


def test_postgresql_urls_default_to_psycopg_driver() -> None:
    settings = Settings(_env_file=None, **_URLS, APP_ENV="dev")

    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.migration_database_url
    assert settings.migration_database_url.startswith("postgresql+psycopg://")


def test_url_de_migracao_e_opcional_no_servico_web(monkeypatch: pytest.MonkeyPatch) -> None:
    """O servico web so precisa do endpoint pooled; o DIRECT (DDL) fica com o Alembic."""
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    settings = Settings(
        _env_file=None,
        DATABASE_URL="postgresql://user:pass@localhost:5432/app",
        APP_ENV="dev",
    )
    assert settings.migration_database_url is None


def test_segredo_fraco_e_aceito_em_dev() -> None:
    """Em dev o atrito de gerar uma chave forte so pra rodar localmente nao vale a pena."""
    settings = Settings(_env_file=None, **_URLS, APP_ENV="dev", JWT_SECRET="change-me")
    assert settings.jwt_secret == "change-me"


@pytest.mark.parametrize("segredo", ["change-me", "", "curta-demais"])
def test_segredo_fraco_e_recusado_fora_de_dev(segredo: str) -> None:
    """Fora de dev, subir com a chave padrao (publica no repo) forjaria qualquer token."""
    with pytest.raises(ValidationError, match="JWT_SECRET invalido"):
        Settings(_env_file=None, **_URLS, APP_ENV="staging", JWT_SECRET=segredo)


def test_segredo_forte_passa_fora_de_dev() -> None:
    forte = "x" * 40
    settings = Settings(_env_file=None, **_URLS, APP_ENV="production", JWT_SECRET=forte)
    assert settings.jwt_secret == forte
