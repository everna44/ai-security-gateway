from fastapi import FastAPI

from main import ChatRequest, ChatResponse

app = FastAPI(title="Mock LLM")


@app.post("/generate")
def generate(request: ChatRequest) -> ChatResponse:
    return ChatResponse(response="[Mock LLM] 테스트용 응답입니다.")
