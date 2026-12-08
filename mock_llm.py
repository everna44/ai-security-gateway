from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from main import ChatRequest, ChatResponse

app = FastAPI(title="Mock LLM")


@app.exception_handler(RequestValidationError)
async def invalid_request(
    _request: Request, exc: RequestValidationError,
) -> JSONResponse:
    detail = [
        {
            "loc": ["body", "prompt"] if error["loc"] == ("body", "prompt") else ["body"],
            "msg": "요청 본문 또는 prompt 값이 올바르지 않습니다.",
        }
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.post("/generate")
def generate(request: ChatRequest) -> ChatResponse:
    return ChatResponse(response="[Mock LLM] 테스트용 응답입니다.")
