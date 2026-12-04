# AI Security Gateway

Python과 FastAPI로 AI Security Gateway 백엔드를 단계적으로 만드는 개인 학습 프로젝트입니다. LAB 01에서는 서버 상태 확인과 채팅 요청 검증을, LAB 02-A에서는 로컬 Mock LLM으로의 HTTP 중계를 구현했습니다. LAB 02-B에서는 중계 전에 민감정보를 탐지하고 정보 유출 방지(DLP) 정책을 적용합니다. LAB 02-C에서는 단일 API Key로 채팅 엔드포인트의 접근을 제어합니다.

## 프로젝트 구조

```text
.
├── main.py             # Gateway 앱, 요청 검증, HTTP 중계
├── auth.py             # X-API-Key 헤더 확인 및 키 비교
├── security.py         # 민감정보 탐지, 정책 적용, 마스킹
├── mock_llm.py         # 테스트용 Mock LLM 앱
├── tests/
│   └── test_main.py    # 정상 및 비정상 API 요청 테스트
├── requirements.txt    # 실행 및 테스트에 필요한 패키지 버전
├── .env.example        # 값이 비어 있는 환경변수 템플릿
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

두 번째 터미널에서 `cp -n .env.example .env`를 실행하고 `.env`의 `GATEWAY_API_KEY=` 뒤에 본인의 키를 설정합니다. 키는 HTTP 헤더에 넣을 수 있는 영문자, 숫자, `-`, `_` 등으로 구성합니다. `.env`는 Git에서 제외되며, 아래 명령으로 환경변수에 내보냅니다.

```bash
source aigw_env/bin/activate
set -a
source ./.env
set +a
DLP_POLICY=block python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Gateway는 기본적으로 `http://127.0.0.1:8001/generate`를 호출합니다. 주소를 바꾸려면 Gateway 실행 환경에서 `LLM_API_URL`에 경로를 포함한 전체 URL을 설정합니다.

## HTTP 요청 중계

1. 클라이언트가 Gateway의 `POST /api/v1/chat`에 `X-API-Key` 헤더와 JSON 본문 `prompt`를 보냅니다. `auth.py`가 헤더 값을 `GATEWAY_API_KEY`와 `hmac.compare_digest`로 비교합니다. 헤더가 없거나 키가 일치하지 않거나 서버 키가 설정되지 않았으면 `401`을 반환하고 DLP와 Mock LLM 호출을 건너뜁니다. `GET /health`는 인증 없이 접근할 수 있습니다.
2. Pydantic이 `prompt`의 문자열 타입과 공백 이외의 문자가 있는지 확인합니다. 검증 실패 시 Gateway는 입력값을 제외한 `422` 응답을 반환하고 Mock LLM을 호출하지 않습니다.
3. `security.py`가 프롬프트를 검사합니다. 차단 시 Gateway는 `403`을 즉시 반환합니다. 통과하거나 마스킹한 프롬프트는 httpx로 Mock LLM의 `POST /generate`에 전달합니다. 요청 타임아웃은 5초입니다.
4. Gateway는 Mock LLM의 문자열 `response`와 DLP 처리 결과인 `security`를 반환합니다. 연결 실패, 비정상 HTTP 상태, 잘못된 JSON 또는 응답 형식은 `502`, 타임아웃은 `504`로 처리합니다.

## DLP 정책

Gateway의 환경변수 `DLP_POLICY`로만 설정합니다. 생략하거나 지원하지 않는 값을 지정하면 `block`을 적용합니다. 탐지 결과가 비어 있으면 어느 정책에서든 프롬프트를 그대로 전달합니다.

| 설정 | 민감정보가 감지된 경우 |
| --- | --- |
| `allow` | 감지 유형을 응답에 표시하고 원문을 전달합니다. |
| `block` | `403`을 반환하고 Mock LLM을 호출하지 않습니다. |
| `mask` | 이메일과 휴대전화 번호를 각각 `[EMAIL]`과 `[PHONE]`으로 치환합니다. 기밀 키워드가 하나라도 있으면 나머지 기밀 내용의 전송을 막기 위해 `403`을 반환합니다. |

감지 유형은 `EMAIL`, `PHONE`, `CONFIDENTIAL`입니다. 기밀 키워드는 `security.py`에 지정한 `사내기밀`, `사내 기밀`, `대외비`입니다. 성공 응답의 `security`와 차단 응답의 `detail.security`에는 각각 설정값 `policy`, 실제 처리 결과 `action`, 감지 유형 목록 `detected_types`가 들어갑니다. DLP 처리 결과와 애플리케이션 로그에는 감지된 원문이나 프롬프트 전체를 담지 않습니다.

정규표현식은 일반적인 이메일과 국내 `01x` 휴대전화 번호의 연속 숫자, 하이픈 또는 공백 표기를 탐지합니다. 국제번호, 비표준 이메일 표기, 글자를 끼워 넣은 번호 등은 놓칠 수 있고 형식만 비슷한 값도 감지할 수 있습니다. 기밀 여부는 지정한 문자열의 포함 여부로 판단하므로 목록 밖 표현과 문맥에 따른 기밀 여부는 판단할 수 없습니다.

## API 호출 예시

두 서버가 실행 중일 때 프로젝트 루트의 다른 터미널에서 `.env`를 읽고 호출합니다.

```bash
source ./.env
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8001/generate \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"안녕하세요"}'
curl http://127.0.0.1:8000/api/v1/chat \
  -H "X-API-Key: $GATEWAY_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"안녕하세요"}'
curl -i http://127.0.0.1:8000/api/v1/chat \
  -H "X-API-Key: $GATEWAY_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"prompt":" "}'
```

| API | 정상 응답 (`200 OK`) |
| --- | --- |
| `GET /health` | `{"status":"ok"}` |
| `POST /generate` | `{"response":"[Mock LLM] 테스트용 응답입니다."}` |
| `POST /api/v1/chat` (기본 정책) | `{"response":"[Mock LLM] 테스트용 응답입니다.","security":{"policy":"block","action":"allow","detected_types":[]}}` |

### Swagger UI에서 인증 확인

1. 브라우저에서 `http://127.0.0.1:8000/docs`를 엽니다.
2. `POST /api/v1/chat`에서 **Try it out**을 누르고 `{"prompt":"안녕하세요"}`를 입력한 뒤 **Execute**를 누릅니다. 인증 설정이 없으면 `401`이 반환됩니다.
3. 상단 **Authorize**에서 `X-API-Key`의 **Value**에 `.env`에 설정한 키 값을 입력하고 **Authorize**, **Close**를 차례로 누릅니다.
4. 같은 요청을 실행하면 `200`과 Mock LLM 응답이 표시됩니다. **Authorize**에서 로그아웃한 뒤 `GET /health`를 실행하면 인증 없이 `200`을 확인할 수 있습니다.

### BLOCK과 MASK 직접 확인

Mock LLM을 실행한 상태에서 아래 요청을 보냅니다. BLOCK Gateway에서는 `403`과 `action: block`이 반환되며 Mock LLM 터미널에 이 요청에 대한 `POST /generate` 접근 로그가 생기지 않습니다.

```bash
curl -i http://127.0.0.1:8000/api/v1/chat \
  -H "X-API-Key: $GATEWAY_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"lab-user@example.test 또는 010-0000-0000으로 연락"}'
```

Gateway를 종료하고 같은 터미널에서 MASK 정책으로 다시 실행합니다.

```bash
DLP_POLICY=mask python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

같은 요청에 `200`, `action: mask`, `detected_types: ["EMAIL","PHONE"]`이 반환됩니다. 프롬프트에 `사내기밀`을 추가하면 MASK에서도 `403`을 반환합니다. Mock LLM은 고정 응답을 반환하며, 실제로 전달된 치환 본문은 다음 절의 pytest로 확인할 수 있습니다.

## 테스트 방법

프로젝트 루트에서 `aigw_env`를 활성화한 뒤 실행합니다. FastAPI `TestClient`가 앱에 직접 요청을 보내고 httpx `MockTransport`가 외부 응답과 예외를 재현하므로 Uvicorn 없이 실행됩니다.

```bash
source aigw_env/bin/activate
python -m pytest -q
```

테스트는 헬스 체크, 정상 중계와 공백 보존, 환경변수로 지정한 URL, 입력 검증 실패 시 LLM 미호출, 연결 오류와 타임아웃, 비정상 상태 및 잘못된 응답 본문, Mock LLM 응답을 검증합니다. DLP 테스트에서는 가상의 연락처를 사용해 차단 시 Mock LLM 호출이 없는지, 마스킹 시 실제 HTTP 요청 본문에 치환값이 들어가는지, 검증 오류에서 원본 입력이 노출되지 않는지 확인합니다.

인증 테스트는 pytest 실행 중 임시 키를 생성합니다. 요청 키의 누락·불일치, 서버 키의 누락·빈 값에서 `401`을 반환하고 DLP와 Mock LLM을 호출하지 않는지 확인합니다. OpenAPI의 채팅 인증 설정과 Mock LLM 요청 헤더도 검증합니다.
