"""证券列表缓存 TTL 的配置读写（环境变量 / config.json / 默认值三种来源）。"""

from __future__ import annotations

import pytest

from easy_tdx import config


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    """把配置目录指到 tmp_path，避免污染开发者真实的 ~/.easy_tdx。"""
    monkeypatch.setattr(config, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "_CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.delenv("EASY_TDX_SECURITY_LIST_TTL", raising=False)
    yield


def test_default_ttl():
    assert config.get_security_list_cache_ttl() == 86400.0


def test_config_json_override():
    config.set_security_list_cache_ttl(3600)
    assert config.get_security_list_cache_ttl() == 3600.0


def test_zero_disables_cache():
    config.set_security_list_cache_ttl(0)
    assert config.get_security_list_cache_ttl() == 0.0


def test_env_overrides_config_json(monkeypatch):
    config.set_security_list_cache_ttl(3600)
    monkeypatch.setenv("EASY_TDX_SECURITY_LIST_TTL", "120")
    assert config.get_security_list_cache_ttl() == 120.0


def test_negative_and_garbage_fall_back_to_default(monkeypatch):
    config.set_security_list_cache_ttl(-5)
    assert config.get_security_list_cache_ttl() == 86400.0
    monkeypatch.setenv("EASY_TDX_SECURITY_LIST_TTL", "not-a-number")
    assert config.get_security_list_cache_ttl() == 86400.0


def test_set_none_removes_key():
    config.set_security_list_cache_ttl(3600)
    config.set_security_list_cache_ttl(None)
    assert config.get_security_list_cache_ttl() == 86400.0
