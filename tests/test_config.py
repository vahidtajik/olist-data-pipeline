import pytest

from olist_pipeline.config import DB_VARS, MONGO_VARS, missing_env, require_env


def test_missing_env_lists_unset_and_empty_names(monkeypatch):
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_PORT", "")
    monkeypatch.delenv("DB_NAME", raising=False)
    assert missing_env(["DB_HOST", "DB_PORT", "DB_NAME"]) == ["DB_PORT", "DB_NAME"]


def test_require_env_exits_with_names_but_never_values(monkeypatch):
    for name in DB_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DB_PASSWORD", "secret-value")
    with pytest.raises(SystemExit) as exc:
        require_env(*DB_VARS)
    message = str(exc.value)
    assert "DB_HOST" in message
    assert "secret-value" not in message


def test_require_env_passes_when_everything_is_set(monkeypatch):
    for name in MONGO_VARS:
        monkeypatch.setenv(name, "x")
    require_env(*MONGO_VARS)