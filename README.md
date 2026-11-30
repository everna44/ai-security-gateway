# AI Security Gateway

Python과 FastAPI로 AI Security Gateway 백엔드를 단계적으로 만드는 개인 학습 프로젝트입니다. LAB 01에서 서버 상태 확인과 채팅 요청 검증을 구현했고, LAB 02-A에서 로컬 Mock LLM으로 채팅 요청을 HTTP로 중계합니다.

## 프로젝트 구조

```text
.
├── main.py             # Gateway 앱, 요청 검증, HTTP 중계
├── mock_llm.py         # 테스트용 Mock LLM 앱
├── tests/
│   └── test_main.py    # 정상 및 비정상 API 요청 테스트
├── requirements.txt    # 실행 및 테스트에 필요한 패키지 버전
├── .gitignore          # 가상환경, 캐시, 환경 변수 파일 제외 설정
└── README.md           # 프로젝트와 실행 방법 안내
```

## 서버 실행

Ubuntu와 Python 3.12 환경에서 프로젝트 루트에 있는 `aigw_env`를 활성화합니다. 패키지를 설치해야 하는 경우에만 `python -m pip install -r requirements.txt`를 실행합니다. 로컬 Mock 서버는 API 키나 결제 설정 없이 실행됩니다.

첫 번째 터미널에서 Mock LLM을 실행합니다.

```bash
source aigw_env/bin/activate
python -m uvicorn mock_llm:app --host 127.0.0.1 --port 8001
```

두 번째 터미널에서 Gateway를 실행합니다.

```bash
source aigw_env/bin/activate
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Gateway는 기본적으로 `http://127.0.0.1:8001/generate`를 호출합니다. 주소를 바꾸려면 Gateway 실행 환경에서 `LLM_API_URL`에 경로를 포함한 전체 URL을 설정합니다.

## HTTP 요청 중계

1. 클라이언트가 Gateway의 `POST /api/v1/chat`에 JSON 본문으로 `prompt`를 보냅니다. Pydantic의 `StrictStr`과 필드 검증기가 문자열 타입과 공백 이외의 문자가 있는지 확인합니다. 검증에 실패하면 `422`를 반환하며 Mock LLM 호출은 발생하지 않습니다.
2. Gateway가 원래 문자열을 유지한 채 httpx로 Mock LLM의 `POST /generate`에 JSON을 보냅니다. httpx의 요청 타임아웃은 5초로 설정되어 있습니다.
3. Gateway가 Mock LLM의 JSON 응답에서 문자열 `response`를 검증해 클라이언트에게 반환합니다. 연결 실패, 비정상 HTTP 상태, 잘못된 JSON 또는 응답 형식은 `502`, 타임아웃은 `504`로 처리합니다.

## API 호출 예시

두 서버가 실행 중일 때 다른 터미널에서 호출합니다.

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8001/generate \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"안녕하세요"}'
curl http://127.0.0.1:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"안녕하세요"}'
curl -i http://127.0.0.1:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"prompt":" "}'
```

| API | 정상 응답 (`200 OK`) |
| --- | --- |
| `GET /health` | `{"status":"ok"}` |
| `POST /generate`, `POST /api/v1/chat` | `{"response":"[Mock LLM] 테스트용 응답입니다."}` |

## 테스트 방법

프로젝트 루트에서 `aigw_env`를 활성화한 뒤 실행합니다. FastAPI `TestClient`가 앱에 직접 요청을 보내고 httpx `MockTransport`가 외부 응답과 예외를 재현하므로 Uvicorn 없이 실행됩니다.

```bash
source aigw_env/bin/activate
python -m pytest -q
```

테스트는 헬스 체크, 정상 중계와 공백 보존, 환경변수로 지정한 URL, 입력 검증 실패 시 LLM 미호출, 연결 오류와 타임아웃, 비정상 상태 및 잘못된 응답 본문, Mock LLM 응답을 검증합니다.
