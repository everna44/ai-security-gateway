import json
from secrets import token_urlsafe
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from main import app, get_llm_client
from mock_llm import app as mock_app


@pytest.fixture
def gateway_api_key(monkeypatch):
    api_key = token_urlsafe()
    monkeypatch.setenv("GATEWAY_API_KEY", api_key)
    return api_key


@pytest.fixture
def gateway(monkeypatch, gateway_api_key):
    monkeypatch.delenv("LLM_API_URL", raising=False)
    monkeypatch.delenv("DLP_POLICY", raising=False)
    upstream = Mock(return_value=httpx.Response(200, json={"response": "[Mock LLM] 테스트 응답"}))

    async def override_llm_client():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as llm_client:
            yield llm_client

    monkeypatch.setitem(app.dependency_overrides, get_llm_client, override_llm_client)
    with TestClient(app, headers={"X-API-Key": gateway_api_key}) as client:
        yield client, upstream


def test_health_returns_ok(gateway):
    client, upstream = gateway
    client.headers.clear()
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    upstream.assert_not_called()


@pytest.mark.parametrize("prompt", ["안녕하세요", "  안녕하세요\n"])
def test_chat_accepts_nonblank_prompt(prompt, gateway):
    client, upstream = gateway
    response = client.post("/api/v1/chat", json={"prompt": prompt})

    assert response.status_code == 200
    assert response.json() == {
        "response": "[Mock LLM] 테스트 응답",
        "security": {"policy": "block", "action": "allow", "detected_types": []},
    }
    upstream.assert_called_once()
    forwarded = upstream.call_args.args[0]
    assert "X-API-Key" not in forwarded.headers
    assert forwarded.method == "POST"
    assert str(forwarded.url) == "http://127.0.0.1:8001/generate"
    assert json.loads(forwarded.content) == {"prompt": prompt}


@pytest.mark.parametrize(
    ("configured", "supplied"),
    [(True, None), (True, ""), (True, "invalid-test-key"), (True, "\xff"),
     (False, None), (False, "invalid-test-key"), ("", "invalid-test-key")],
)
def test_chat_rejects_unauthenticated_requests(
    gateway, gateway_api_key, monkeypatch, caplog, configured, supplied
):
    client, upstream = gateway
    del client.headers["X-API-Key"]
    if configured is False:
        monkeypatch.delenv("GATEWAY_API_KEY")
    elif configured == "":
        monkeypatch.setenv("GATEWAY_API_KEY", "")
    inspect_prompt = Mock()
    monkeypatch.setattr("main.inspect_prompt", inspect_prompt)
    headers = {} if supplied is None else {b"X-API-Key": supplied.encode("latin-1")}

    response = client.post("/api/v1/chat", headers=headers, json={"prompt": "대외비"})

    assert response.status_code == 401
    assert response.json() == {"detail": "유효한 API Key가 필요합니다."}
    for value in filter(None, (gateway_api_key, supplied)):
        assert value not in response.text
        assert value not in caplog.text
    inspect_prompt.assert_not_called()
    upstream.assert_not_called()


def test_chat_requires_api_key_before_reporting_malformed_json(gateway):
    client, upstream = gateway
    del client.headers["X-API-Key"]
    response = client.post("/api/v1/chat", content="{", headers={"Content-Type": "application/json"})

    assert response.status_code == 401
    upstream.assert_not_called()


def test_openapi_declares_api_key_only_for_chat(gateway):
    client, _ = gateway
    schema = client.get("/openapi.json").json()

    assert schema["components"]["securitySchemes"]["APIKeyHeader"] == {
        "type": "apiKey", "in": "header", "name": "X-API-Key",
    }
    assert schema["paths"]["/api/v1/chat"]["post"]["security"] == [{"APIKeyHeader": []}]
    assert "security" not in schema["paths"]["/health"]["get"]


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


@pytest.mark.parametrize(
    ("body", "location"),
    [
        ('{"prompt": ["lab-user@example.test", "010-0000-0000"]}', ["body", "prompt"]),
        ('{"prompt": "lab-user@example.test 010-0000-0000"', ["body"]),
    ],
)
def test_mock_llm_validation_response_omits_sensitive_input(body, location, caplog):
    with TestClient(mock_app) as client:
        response = client.post(
            "/generate", content=body, headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 422
    assert response.json() == {
        "detail": [{"loc": location, "msg": "요청 본문 또는 prompt 값이 올바르지 않습니다."}],
    }
    for value in ("lab-user@example.test", "010-0000-0000"):
        assert value not in response.text
        assert value not in caplog.text


@pytest.mark.parametrize(
    ("policy", "prompt", "detected_types"),
    [
        (None, "lab-user@example.test", ["EMAIL"]),
        ("block", "010-0000-0000", ["PHONE"]),
        ("block", "사내기밀", ["CONFIDENTIAL"]),
        ("mask", "사내 기밀 lab-user@example.test", ["EMAIL", "CONFIDENTIAL"]),
        ("mask", "대외비", ["CONFIDENTIAL"]),
        ("unknown", "lab-user@example.test", ["EMAIL"]),
    ],
)
def test_dlp_blocks_without_calling_upstream(gateway, monkeypatch, policy, prompt, detected_types):
    client, upstream = gateway
    if policy is not None:
        monkeypatch.setenv("DLP_POLICY", policy)

    response = client.post("/api/v1/chat?DLP_POLICY=allow", json={
        "prompt": prompt, "policy": "allow", "DLP_POLICY": "allow",
    })

    assert response.status_code == 403
    assert response.json()["detail"]["security"] == {
        "policy": "mask" if policy == "mask" else "block",
        "action": "block",
        "detected_types": detected_types,
    }
    for value in prompt.split():
        assert value not in response.text
    upstream.assert_not_called()


@pytest.mark.parametrize("phone", ["010-0000-0000", "01000000000", "010 0000 0000"])
def test_dlp_masks_all_matches_before_forwarding(gateway, monkeypatch, phone):
    client, upstream = gateway
    monkeypatch.setenv("DLP_POLICY", "mask")
    email = "lab.user+demo@example.test"
    response = client.post("/api/v1/chat", json={"prompt": f"  {email}, {phone}, {email}\n"})

    assert response.status_code == 200
    assert response.json()["security"] == {
        "policy": "mask", "action": "mask", "detected_types": ["EMAIL", "PHONE"],
    }
    assert email not in response.text
    assert phone not in response.text
    upstream.assert_called_once()
    assert json.loads(upstream.call_args.args[0].content) == {
        "prompt": "  [EMAIL], [PHONE], [EMAIL]\n",
    }


def test_dlp_allow_reports_detection_and_forwards_original(gateway, monkeypatch):
    client, upstream = gateway
    monkeypatch.setenv("DLP_POLICY", "allow")
    prompt = "사내기밀 lab-user@example.test 010-0000-0000"

    response = client.post("/api/v1/chat", json={"prompt": prompt})

    assert response.status_code == 200
    assert response.json()["security"] == {
        "policy": "allow", "action": "allow", "detected_types": ["EMAIL", "PHONE", "CONFIDENTIAL"],
    }
    assert prompt not in response.text
    upstream.assert_called_once()
    assert json.loads(upstream.call_args.args[0].content) == {"prompt": prompt}


@pytest.mark.parametrize("body", [
    '{"prompt": ["lab-user@example.test"]}',
    '{"lab-user@example.test": "010-0000-0000"}',
    '{"prompt": "lab-user@example.test 010-0000-0000"',
])
def test_validation_response_omits_sensitive_input(gateway, body, caplog):
    client, upstream = gateway

    response = client.post("/api/v1/chat", content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    for value in ("lab-user@example.test", "010-0000-0000"):
        assert value not in response.text
        assert value not in caplog.text
    upstream.assert_not_called()


@pytest.mark.parametrize(
    ("policy", "prompt", "authenticated", "upstream_error", "expected"),
    [
        ("block", "hello", True, None, (True, "block", "allow", [], 200)),
        ("block", "demo@example.test", True, None, (True, "block", "block", ["EMAIL"], 403)),
        ("mask", "demo@example.test", True, None, (True, "mask", "mask", ["EMAIL"], 200)),
        ("mask", "demo@example.test", True, httpx.ConnectError, (True, "mask", "error", ["EMAIL"], 502)),
        ("block", "hello", True, httpx.ReadTimeout, (True, "block", "error", [], 504)),
        ("block", " ", True, None, (True, None, "invalid", None, 422)),
        ("block", None, True, None, (True, None, "invalid", None, 422)),
        ("block", "hello", False, None, (False, None, "denied", None, 401)),
        ("block", None, False, None, (False, None, "denied", None, 401)),
    ],
)
def test_audit_records_chat_outcome(gateway, monkeypatch, audit_writer, policy, prompt,
                                    authenticated, upstream_error, expected):
    client, upstream = gateway
    monkeypatch.setenv("DLP_POLICY", policy)
    if not authenticated:
        del client.headers["X-API-Key"]
    if upstream_error:
        upstream.side_effect = upstream_error("mock upstream error")

    if prompt is None:
        response = client.post("/api/v1/chat", content="{", headers={"Content-Type": "application/json"})
    else:
        response = client.post("/api/v1/chat", json={"prompt": prompt})

    assert response.status_code == expected[-1]
    audit_writer.assert_awaited_once()
    record = audit_writer.await_args.args[0]
    assert (record.auth_success, record.policy, record.action, record.detected_types, record.status_code) == expected
    assert record.request_id.version == 4
    assert record.created_at.utcoffset().total_seconds() == 0
    assert record.latency_ms >= 0


def test_audit_skips_other_endpoints(gateway, audit_writer):
    client, _ = gateway
    assert client.get("/health").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/api/v1/chat").status_code == 405
    audit_writer.assert_not_awaited()


def test_unhandled_chat_failure_records_unchecked_dlp(gateway, monkeypatch, audit_writer):
    monkeypatch.setattr("main.inspect_prompt", Mock(side_effect=RuntimeError("mock internal error")))
    with TestClient(app, headers=gateway[0].headers, raise_server_exceptions=False) as client:
        assert client.post("/api/v1/chat", json={"prompt": "hello"}).status_code == 500

    audit_writer.assert_awaited_once()
    record = audit_writer.await_args.args[0]
    assert (record.auth_success, record.policy, record.action, record.detected_types, record.status_code) == (
        True, None, "error", None, 500,
    )


def test_database_failure_preserves_dlp_response(gateway, monkeypatch, caplog):
    import psycopg
    from unittest.mock import AsyncMock

    from database import save_request_log

    client, upstream = gateway
    secret = token_urlsafe()
    monkeypatch.setenv("DB_PASSWORD", secret)
    monkeypatch.setenv("DB_NAME", "unused")
    monkeypatch.setenv("DB_USER", "unused")
    connect = AsyncMock(side_effect=psycopg.OperationalError(secret))
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", connect)
    monkeypatch.setattr("main.save_request_log", save_request_log)

    assert client.post("/api/v1/chat", json={"prompt": "demo@example.test"}).status_code == 403
    connect.assert_awaited_once()
    upstream.assert_not_called()
    assert "요청 감사 로그를 PostgreSQL에 저장하지 못했습니다." in caplog.text
    assert secret not in caplog.text


def test_audit_leaves_authentication_unset_when_body_decoding_fails(gateway, audit_writer):
    client, upstream = gateway
    response = client.post(
        "/api/v1/chat", content=bytes([255]), headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    upstream.assert_not_called()
    audit_writer.assert_awaited_once()
    record = audit_writer.await_args.args[0]
    assert (record.auth_success, record.policy, record.action, record.detected_types, record.status_code) == (
        None, None, "error", None, 400,
    )
