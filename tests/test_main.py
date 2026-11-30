import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from main import app, get_llm_client
from mock_llm import app as mock_app


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.delenv("LLM_API_URL", raising=False)
    upstream = Mock(return_value=httpx.Response(200, json={"response": "[Mock LLM] 테스트 응답"}))

    async def override_llm_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as llm_client:
            yield llm_client

    monkeypatch.setitem(app.dependency_overrides, get_llm_client, override_llm_client)
    with TestClient(app) as client:
        yield client, upstream


def test_health_returns_ok(gateway):
    client, upstream = gateway
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    upstream.assert_not_called()


@pytest.mark.parametrize("prompt", ["안녕하세요", "  안녕하세요\n"])
def test_chat_accepts_nonblank_prompt(prompt, gateway):
    client, upstream = gateway
    response = client.post("/api/v1/chat", json={"prompt": prompt})

    assert response.status_code == 200
    assert response.json() == {"response": "[Mock LLM] 테스트 응답"}
    upstream.assert_called_once()
    forwarded = upstream.call_args.args[0]
    assert forwarded.method == "POST"
    assert str(forwarded.url) == "http://127.0.0.1:8001/generate"
    assert json.loads(forwarded.content) == {"prompt": prompt}


@pytest.mark.parametrize(
    "payload",
    [
        {"prompt": ""},
        {"prompt": " \t\n"},
        {"prompt": 123},
        {"prompt": True},
        {"prompt": None},
        {"prompt": []},
        {"prompt": {}},
        {},
    ],
)
def test_chat_rejects_invalid_prompt(payload, gateway):
    client, upstream = gateway
    response = client.post("/api/v1/chat", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "prompt"]
    upstream.assert_not_called()


def test_chat_uses_configured_url(gateway, monkeypatch):
    client, upstream = gateway
    url = "http://llm.test/custom"
    monkeypatch.setenv("LLM_API_URL", url)

    assert client.post("/api/v1/chat", json={"prompt": "안녕하세요"}).status_code == 200
    assert str(upstream.call_args.args[0].url) == url


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(httpx.ConnectError, 502), (httpx.ConnectTimeout, 504), (httpx.ReadTimeout, 504)],
)
def test_chat_handles_transport_errors(gateway, error, status_code):
    client, upstream = gateway
    upstream.side_effect = error("upstream error")

    response = client.post("/api/v1/chat", json={"prompt": "안녕하세요"})

    assert response.status_code == status_code


@pytest.mark.parametrize(
    "upstream_response",
    [
        httpx.Response(503, json={"response": "unavailable"}),
        httpx.Response(302, headers={"Location": "/other"}),
        httpx.Response(200, text="invalid JSON"),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"response": 123}),
    ],
)
def test_chat_handles_invalid_upstream_response(gateway, upstream_response):
    client, upstream = gateway
    upstream.return_value = upstream_response

    response = client.post("/api/v1/chat", json={"prompt": "안녕하세요"})

    assert response.status_code == 502


def test_mock_llm_returns_labeled_response():
    with TestClient(mock_app) as client:
        response = client.post("/generate", json={"prompt": "안녕하세요"})

    assert response.status_code == 200
    assert response.json() == {"response": "[Mock LLM] 테스트용 응답입니다."}
