from app.core.config import Settings


def test_postgresql_urls_default_to_psycopg_driver() -> None:
    settings = Settings(
        DATABASE_URL="postgresql://user:pass@localhost:5432/app",
        MIGRATION_DATABASE_URL="postgresql://user:pass@localhost:5432/app",
    )

    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.migration_database_url.startswith("postgresql+psycopg://")
