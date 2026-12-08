import os
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from time import perf_counter
from typing import Annotated
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, StrictStr, field_validator
from starlette.requests import Request
from starlette.routing import get_route_path

from auth import api_key_header, require_api_key
from database import RequestLog, save_request_log
from security import SecurityResult, inspect_prompt

app = FastAPI(title="AI Security Gateway")
DEFAULT_LLM_API_URL = "http://127.0.0.1:8001/generate"
LLM_TIMEOUT_SECONDS = 5.0
CHAT_PATH = "/api/v1/chat"


@app.middleware("http")
async def audit_chat(
    request: Request, call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    if request.method != "POST" or get_route_path(request.scope) != CHAT_PATH:
        return await call_next(request)

    request_id = uuid4()
    created_at = datetime.now(UTC)
    start = perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        auth_success = getattr(request.state, "auth_success", None)
        security = getattr(request.state, "security_result", None)
        action = "error"
        if status_code == 401 and auth_success is False:
            action = "denied"
        elif status_code == 422:
            action = "invalid"
        elif security is not None and (status_code < 400 or status_code == 403):
            action = security.action
        await save_request_log(RequestLog(
            request_id=request_id,
            created_at=created_at,
            auth_success=auth_success,
            policy=security.policy if security else None,
            action=action,
            detected_types=list(security.detected_types) if security else None,
            status_code=status_code,
            latency_ms=int((perf_counter() - start) * 1000),
        ))


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    if any(error["type"] == "json_invalid" for error in errors):
        # FastAPI can reject malformed JSON before resolving route dependencies.
        await require_api_key(request, await api_key_header(request))
    detail = [
        {
            "loc": ["body", "prompt"] if error["loc"] == ("body", "prompt") else ["body"],
            "msg": "요청 본문 또는 prompt 값이 올바르지 않습니다.",
        }
        for error in errors
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


class ChatRequest(BaseModel):
    prompt: StrictStr

    @field_validator("prompt")
    @classmethod
    def validate_prompt(cls, prompt: str) -> str:
        if not prompt.strip():
            raise ValueError("prompt must contain at least one non-whitespace character")
        return prompt


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


class ChatResponse(BaseModel):
    response: StrictStr


class GatewayResponse(ChatResponse):
    security: SecurityResult


async def get_llm_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS) as client:
        yield client


@app.post(
    CHAT_PATH,
    dependencies=[Depends(require_api_key)],
    responses={
        401: {"description": "유효한 API Key가 필요함"},
        403: {"description": "DLP 정책에 따라 차단됨"},
    },
)
async def chat(
    request: ChatRequest,
    http_request: Request,
    client: Annotated[httpx.AsyncClient, Depends(get_llm_client)],
) -> GatewayResponse:
    prompt, security = inspect_prompt(request.prompt)
    http_request.state.security_result = security
    if prompt is None:
        raise HTTPException(
            403,
            {"message": "DLP 정책에 따라 요청이 차단되었습니다.", "security": vars(security)},
        )

    url = os.getenv("LLM_API_URL", DEFAULT_LLM_API_URL)
    try:
        upstream = await client.post(url, json={"prompt": prompt})
        upstream.raise_for_status()
        result = ChatResponse.model_validate(upstream.json())
        return GatewayResponse(response=result.response, security=security)
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "LLM 응답 시간이 초과되었습니다.") from exc
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise HTTPException(502, "LLM 서비스의 응답을 처리할 수 없습니다.") from exc
