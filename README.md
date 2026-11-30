# AI Security Gateway

Python과 FastAPI로 AI Security Gateway 백엔드를 단계적으로 만드는 개인 학습 프로젝트입니다. LAB 01에서는 서버 상태 확인과 채팅 요청 검증을 구현합니다. 향후에는 LLM API 중계, 민감정보 탐지 및 차단, 사용자 인증, 데이터베이스 연동, Docker 기반 운영을 추가할 예정입니다.

## 프로젝트 구조

```text
.
├── main.py             # FastAPI 앱, 요청 모델, API 라우트
├── tests/
│   └── test_main.py    # 정상 및 비정상 API 요청 테스트
├── requirements.txt    # 실행 및 테스트에 필요한 패키지 버전
├── .gitignore          # 가상환경, 캐시, 환경 변수 파일 제외 설정
└── README.md           # 프로젝트와 실행 방법 안내
```

## 실행 방법

Ubuntu와 Python 3.12 환경에서 프로젝트 루트에 있는 `aigw_env`를 활성화합니다. 패키지를 설치해야 하는 경우에만 `python -m pip install -r requirements.txt`를 실행합니다.

```bash
source aigw_env/bin/activate
python -m uvicorn main:app --reload
```

다른 터미널에서 API를 호출할 수 있습니다.

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"안녕하세요"}'
```

| API | 정상 응답 (`200 OK`) |
| --- | --- |
| `GET /health` | `{"status":"ok"}` |
| `POST /api/v1/chat` | `{"response":"LAB 01 임시 응답입니다."}` |

채팅 API는 JSON 본문에 `prompt` 필드를 요구합니다. Pydantic의 `StrictStr`이 문자열 타입을 확인하고, 필드 검증기가 `strip()`으로 공백을 제외한 문자가 있는지 검사합니다. 앞뒤에 공백이 있는 문장도 유효하며 원래 문자열을 유지합니다. 필드가 누락되거나 값이 문자열이 아니거나 빈 문자열 또는 공백뿐이면 FastAPI가 `422`를 반환합니다. 검증을 통과하면 고정된 임시 응답을 반환합니다.

## 테스트 방법

프로젝트 루트에서 `aigw_env`를 활성화한 뒤 실행합니다. 테스트 클라이언트가 FastAPI 앱에 직접 요청을 보내므로 Uvicorn을 먼저 실행할 필요는 없습니다.

```bash
source aigw_env/bin/activate
python -m pytest -q
```

테스트는 헬스 체크, 정상 채팅 요청, 앞뒤 공백이 있는 정상 요청, 빈 문자열과 공백 문자열, 숫자·불리언·`null`·배열·객체, 필드 누락을 검증합니다.
