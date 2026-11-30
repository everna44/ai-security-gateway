import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("prompt", ["안녕하세요", "  안녕하세요\n"])
def test_chat_accepts_nonblank_prompt(prompt):
    response = client.post("/api/v1/chat", json={"prompt": prompt})

    assert response.status_code == 200
    assert response.json() == {"response": "LAB 01 임시 응답입니다."}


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
def test_chat_rejects_invalid_prompt(payload):
    response = client.post("/api/v1/chat", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "prompt"]
