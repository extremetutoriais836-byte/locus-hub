import pytest

from app import config


def test_prod_sem_jwt_secret_recusa_subir(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.setenv("CRON_SECRET", "x")
    with pytest.raises(config.ConfigError):
        config.load_settings()


def test_prod_com_segredo_curto_recusa(monkeypatch):
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("JWT_SECRET", "curto")
    monkeypatch.setenv("CRON_SECRET", "x")
    with pytest.raises(config.ConfigError):
        config.load_settings()


def test_dev_sem_segredo_gera_aleatorio(monkeypatch):
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    a, b = config.load_settings(), config.load_settings()
    assert len(a.jwt_secret) == 64 and a.jwt_secret != b.jwt_secret
