import hmac
import os
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(
    request: Request, api_key: Annotated[str | None, Depends(api_key_header)],
) -> None:
    expected_key = os.getenv("GATEWAY_API_KEY")
    if not expected_key or not api_key or not hmac.compare_digest(
        api_key.encode("utf-8"), expected_key.encode("utf-8")
    ):
        request.state.auth_success = False
        raise HTTPException(
            status_code=401,
            detail="유효한 API Key가 필요합니다.",
            headers={"WWW-Authenticate": "APIKey"},
        )
    request.state.auth_success = True
