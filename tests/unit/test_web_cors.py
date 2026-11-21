"""CORS 白名单：默认只允许本机前端，阻止任意网页访问本地 API。"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from easy_tdx.web import create_app


def _preflight(origin: str) -> Any:
    client = TestClient(create_app())
    return client.options(
        "/api/v1/meta",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )


def test_local_origin_allowed() -> None:
    response = _preflight("http://127.0.0.1:5173")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_remote_origin_rejected_by_default() -> None:
    response = _preflight("https://evil.example")
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_explicit_origin_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EASY_TDX_CORS_ORIGINS", "https://trusted.example")
    response = _preflight("https://trusted.example")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://trusted.example"
