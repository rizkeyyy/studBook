from studbook_scraper.config import Settings


def test_default_settings_are_safe(monkeypatch) -> None:
    for key in (
        "SCRAPER_REQUESTS_PER_SECOND",
        "SCRAPER_CONNECT_TIMEOUT_SECONDS",
        "SCRAPER_READ_TIMEOUT_SECONDS",
        "SCRAPER_MAX_RETRIES",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings.from_env()

    assert settings.requests_per_second == 1.0
    assert settings.max_retries == 4
    assert settings.database_enabled is False
    assert settings.database_url is None
    assert settings.db_port == 5432
    assert settings.database_schema == "public"


def test_db_host_settings_from_env(monkeypatch) -> None:
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_PORT", "5433")
    monkeypatch.setenv("DB_USER", "postgres")
    monkeypatch.setenv("DB_PASSWORD", "secret")
    monkeypatch.setenv("DB_NAME", "studbook_staging")
    monkeypatch.setenv("DATABASE_SCHEMA", "staging")

    settings = Settings.from_env()

    assert settings.db_host == "localhost"
    assert settings.db_port == 5433
    assert settings.db_user == "postgres"
    assert settings.db_password == "secret"
    assert settings.db_name == "studbook_staging"
    assert settings.database_schema == "staging"


def test_blank_db_port_uses_default(monkeypatch) -> None:
    monkeypatch.setenv("DB_PORT", "")

    settings = Settings.from_env()

    assert settings.db_port == 5432
