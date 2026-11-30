from fastapi import FastAPI
from pydantic import BaseModel, StrictStr, field_validator

app = FastAPI(title="AI Security Gateway")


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


@app.post("/api/v1/chat")
def chat(request: ChatRequest) -> dict[str, str]:
    return {"response": "LAB 01 임시 응답입니다."}
