"""Safe defaults in backend/app/config.py: demo sign-in is off unless switched on, and a deployed server
refuses to start with the placeholder or a short JWT_SECRET (anyone could forge a token with it)."""

from __future__ import annotations

import pytest

from backend.app.config import PLACEHOLDER_JWT_SECRET, Settings, check_secrets

STRONG = "x" * 32


def fresh(monkeypatch, **env) -> Settings:
    """Settings from these variables only: no .env file and none of the test-suite overrides."""
    for key in ("APP_ENV", "JWT_SECRET", "DEMO_LOGIN"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_demo_login_is_off_by_default(monkeypatch):
    assert fresh(monkeypatch).DEMO_LOGIN is False
    assert fresh(monkeypatch, DEMO_LOGIN="true").DEMO_LOGIN is True


@pytest.mark.parametrize("app_env", ["dev", "test", "DEV", " test "])
def test_dev_and_test_accept_the_placeholder(monkeypatch, app_env):
    check_secrets(fresh(monkeypatch, APP_ENV=app_env))  # the default secret is the placeholder
    check_secrets(fresh(monkeypatch, APP_ENV=app_env, JWT_SECRET="short"))


@pytest.mark.parametrize("app_env", ["prod", "production", "staging", "demo", ""])
@pytest.mark.parametrize("secret", [PLACEHOLDER_JWT_SECRET, "change-me-in-your-env-but-it-is-long-enough", "x" * 31,
                                    "", "                                    "])
def test_other_environments_refuse_a_weak_secret(monkeypatch, app_env, secret):
    with pytest.raises(RuntimeError) as e:
        check_secrets(fresh(monkeypatch, APP_ENV=app_env, JWT_SECRET=secret))
    message = str(e.value)
    assert "JWT_SECRET" in message and "openssl rand -hex 32" in message
    assert secret.strip() == "" or secret not in message  # the error never echoes the secret


def test_other_environments_accept_a_strong_secret(monkeypatch):
    check_secrets(fresh(monkeypatch, APP_ENV="prod", JWT_SECRET=STRONG))


def test_the_app_will_not_start_in_prod_with_the_placeholder(monkeypatch):
    from backend.app.config import get_settings
    from backend.app.main import create_app

    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("JWT_SECRET", PLACEHOLDER_JWT_SECRET)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            create_app()
        monkeypatch.setenv("JWT_SECRET", STRONG)
        get_settings.cache_clear()
        assert create_app() is not None
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
