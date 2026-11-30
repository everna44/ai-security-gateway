import os
from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, StrictStr, field_validator

app = FastAPI(title="AI Security Gateway")
DEFAULT_LLM_API_URL = "http://127.0.0.1:8001/generate"
LLM_TIMEOUT_SECONDS = 5.0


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


async def get_llm_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS) as client:
        yield client


@app.post("/api/v1/chat")
async def chat(
    request: ChatRequest,
    client: Annotated[httpx.AsyncClient, Depends(get_llm_client)],
) -> ChatResponse:
    url = os.getenv("LLM_API_URL", DEFAULT_LLM_API_URL)
    try:
        upstream = await client.post(url, json={"prompt": request.prompt})
        upstream.raise_for_status()
        return ChatResponse.model_validate(upstream.json())
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "LLM 응답 시간이 초과되었습니다.") from exc
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise HTTPException(502, "LLM 서비스의 응답을 처리할 수 없습니다.") from exc
