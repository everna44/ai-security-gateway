import asyncio
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import psycopg

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 2
STATEMENT_TIMEOUT_MS = 2000
WRITE_TIMEOUT_SECONDS = 4


@dataclass(frozen=True)
class RequestLog:
    request_id: UUID
    created_at: datetime
    auth_success: bool | None
    policy: str | None
    action: str
    detected_types: list[str] | None
    status_code: int
    latency_ms: int


def connection_parameters() -> dict[str, str | int]:
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.environ["DB_NAME"],
        "user": os.environ["DB_USER"],
        "password": os.environ["DB_PASSWORD"],
        "connect_timeout": CONNECT_TIMEOUT_SECONDS,
        "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
    }


async def save_request_log(record: RequestLog) -> None:
    try:
        async with asyncio.timeout(WRITE_TIMEOUT_SECONDS):
            async with await psycopg.AsyncConnection.connect(**connection_parameters()) as conn:
                await conn.execute(
                    """
                    INSERT INTO public.request_logs (
                        request_id, created_at, auth_success, policy, action,
                        detected_types, status_code, latency_ms
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        record.request_id, record.created_at, record.auth_success,
                        record.policy, record.action, record.detected_types,
                        record.status_code, record.latency_ms,
                    ),
                )
    except (psycopg.Error, KeyError, ValueError, OSError):
        logger.warning("요청 감사 로그를 PostgreSQL에 저장하지 못했습니다.")
