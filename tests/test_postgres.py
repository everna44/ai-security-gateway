import os
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import AsyncMock

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from database import connection_parameters, save_request_log
from main import app, get_llm_client

pytestmark = pytest.mark.postgres
TEST_DATABASE = "aigw_test_db"
SCHEMA = Path(__file__).resolve().parents[1] / "schema.sql"


def test_chat_persists_audit_records(monkeypatch):
    if os.getenv("TEST_DB_NAME") != TEST_DATABASE:
        pytest.fail("Set TEST_DB_NAME=aigw_test_db before using --postgres")
    if not os.getenv("DB_USER") or not os.getenv("DB_PASSWORD"):
        pytest.fail("Set DB_USER and DB_PASSWORD before using --postgres")

    monkeypatch.setenv("DB_NAME", TEST_DATABASE)
    params = connection_parameters()
    connect_async = psycopg.AsyncConnection.connect

    async def verified_connect(**kwargs):
        conn = await connect_async(**kwargs)
        try:
            cursor = await conn.execute("SELECT current_database()")
            if await cursor.fetchone() != (TEST_DATABASE,):
                pytest.fail("Refusing audit writes outside aigw_test_db")
        except BaseException:
            await conn.close()
            raise
        return conn

    monkeypatch.setattr(psycopg.AsyncConnection, "connect", verified_connect)
    writer = AsyncMock(wraps=save_request_log)
    monkeypatch.setattr("main.save_request_log", writer)

    async def mock_llm_client():
        transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"response": "mock"}))
        async with httpx.AsyncClient(transport=transport) as client:
            yield client

    monkeypatch.setitem(app.dependency_overrides, get_llm_client, mock_llm_client)
    key = token_urlsafe()
    monkeypatch.setenv("GATEWAY_API_KEY", key)
    monkeypatch.setenv("DLP_POLICY", "block")

    with psycopg.connect(**params) as conn:
        if conn.execute("SELECT current_database()").fetchone() != (TEST_DATABASE,):
            pytest.fail("Refusing schema changes outside aigw_test_db")
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        conn.commit()

        try:
            with TestClient(app) as client:
                headers = {"X-API-Key": key}
                assert client.post("/api/v1/chat", json={"prompt": "hello"}, headers=headers).status_code == 200
                assert client.post("/api/v1/chat", json={"prompt": "hello"}).status_code == 401
                assert client.post("/api/v1/chat", json={"prompt": "demo@example.test"}, headers=headers).status_code == 403

            assert writer.await_count == 3
            ids = [call.args[0].request_id for call in writer.await_args_list]
            rows = conn.execute(
                """
                SELECT request_id, created_at, auth_success, policy, action,
                       detected_types, status_code, latency_ms
                FROM public.request_logs WHERE request_id = ANY(%s)
                """,
                (ids,),
            ).fetchall()
            assert len(rows) == 3
            by_id = {row[0]: row for row in rows}
            assert by_id[ids[0]][2:7] == (True, "block", "allow", [], 200)
            assert by_id[ids[1]][2:7] == (False, None, "denied", None, 401)
            assert by_id[ids[2]][2:7] == (True, "block", "block", ["EMAIL"], 403)
            assert all(row[1].utcoffset() is not None and row[7] >= 0 for row in rows)
        finally:
            conn.rollback()
            ids = [call.args[0].request_id for call in writer.await_args_list]
            if ids:
                conn.execute("DELETE FROM public.request_logs WHERE request_id = ANY(%s)", (ids,))
