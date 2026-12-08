# AI Security Gateway

Python과 FastAPI로 AI Security Gateway 백엔드를 단계적으로 만드는 개인 학습 프로젝트입니다. LAB 01에서는 서버 상태 확인과 채팅 요청 검증을, LAB 02-A에서는 로컬 Mock LLM으로의 HTTP 중계를 구현했습니다. LAB 02-B에서는 중계 전에 민감정보를 탐지하고 정보 유출 방지(DLP) 정책을 적용합니다. LAB 02-C에서는 단일 API Key로 채팅 엔드포인트의 접근을 제어합니다. LAB 03-A에서는 채팅 요청의 처리 결과를 PostgreSQL 16에 감사 기록으로 저장합니다. LAB 03-B에서는 Gateway, Mock LLM, PostgreSQL을 Docker Compose로 함께 실행합니다.

## 프로젝트 구조

```text
.
├── main.py             # Gateway 앱, 요청 검증, HTTP 중계
├── auth.py             # X-API-Key 헤더 확인 및 키 비교
├── security.py         # 민감정보 탐지, 정책 적용, 마스킹
├── database.py         # psycopg 비동기 연결 및 감사 로그 저장
├── schema.sql          # 재실행 가능한 PostgreSQL 테이블 초기화
├── mock_llm.py         # 테스트용 Mock LLM 앱
├── tests/
│   ├── conftest.py    # 기본 테스트의 DB 모킹 및 통합 테스트 옵션
│   ├── test_main.py   # API 동작 및 감사 로그 검증
│   └── test_postgres.py # 실제 PostgreSQL 저장 통합 테스트
├── pytest.ini          # PostgreSQL 통합 테스트 마커
├── requirements.txt    # 실행 및 테스트에 필요한 패키지 버전
├── Dockerfile          # Gateway와 Mock LLM이 공유하는 Python 이미지
├── compose.yaml        # 서비스, 헬스 체크, PostgreSQL 볼륨 구성
├── .dockerignore       # 이미지 빌드에 필요한 파일만 컨텍스트에 포함
├── .env.docker.example # Docker Compose 환경변수 예시
├── .env.example        # 인증 및 PostgreSQL 환경변수 예시
├── .gitignore          # 가상환경, 캐시, 환경 변수 파일 제외 설정
└── README.md           # 프로젝트와 실행 방법 안내
```

## PostgreSQL 초기화 (Ubuntu 직접 실행)

PostgreSQL 16에서 `aigw_user` 역할과 `aigw_db`를 준비합니다. 초기화에 사용하는 역할은 대상 DB의 `public` 스키마에 테이블을 생성할 권한이 필요합니다. 기존 `.env`의 `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`를 확인한 뒤 프로젝트 루트에서 실행합니다. `psql -W`가 요청하면 DB 비밀번호를 입력합니다.

```bash
set -a
source ./.env
set +a
psql -X -W -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
  -v ON_ERROR_STOP=1 -f schema.sql
```

`schema.sql`은 `CREATE TABLE IF NOT EXISTS`를 사용합니다. 재실행해도 기존 행을 보존합니다. 기존 테이블의 열 구성을 변경하는 마이그레이션은 별도로 적용해야 합니다.

## 서버 실행 (Ubuntu 직접 실행)

Ubuntu와 Python 3.12 환경에서 프로젝트 루트에 있는 `aigw_env`를 활성화합니다. 패키지를 설치해야 하는 경우에만 `python -m pip install -r requirements.txt`를 실행합니다. 로컬 Mock 서버는 API 키나 결제 설정 없이 실행됩니다.

첫 번째 터미널에서 Mock LLM을 실행합니다.

```bash
source aigw_env/bin/activate
python -m uvicorn mock_llm:app --host 127.0.0.1 --port 8001
```

두 번째 터미널에서 `.env`가 없으면 `cp -n .env.example .env`로 만듭니다. DB 설정을 채우고 `.env`의 `GATEWAY_API_KEY=` 뒤에 본인의 키를 설정합니다. 키는 HTTP 헤더에 넣을 수 있는 영문자, 숫자, `-`, `_` 등으로 구성합니다. `.env`는 Git에서 제외되며, 아래 명령으로 환경변수에 내보냅니다.

```bash
source aigw_env/bin/activate
set -a
source ./.env
set +a
DLP_POLICY=block python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Gateway는 기본적으로 `http://127.0.0.1:8001/generate`를 호출합니다. 주소를 바꾸려면 Gateway 실행 환경에서 `LLM_API_URL`에 경로를 포함한 전체 URL을 설정합니다.

## LAB 03-B Docker Compose 실행

| 서비스 | 역할 | 접속 주소 |
| --- | --- | --- |
| `gateway` | FastAPI 인증, DLP, 중계, 감사 기록 | 호스트 `127.0.0.1:8000` → 컨테이너 `0.0.0.0:8000` |
| `mock-llm` | 테스트용 Mock LLM | Compose 네트워크의 `http://mock-llm:8001/generate` |
| `postgres` | PostgreSQL 16 감사 로그 DB | Compose 네트워크의 `postgres:5432` |

Gateway와 Mock LLM은 동일한 Python 3.12 이미지를 공유하고 각자의 Uvicorn 명령을 비관리자 계정으로 실행합니다. Mock LLM과 PostgreSQL에는 호스트 포트 매핑이 없습니다. Gateway는 두 서비스의 헬스 체크가 통과한 뒤 시작합니다. PostgreSQL은 TCP 연결 준비 상태를, Python 서비스는 각자의 HTTP 엔드포인트를 확인합니다. Gateway의 `/health`는 웹 프로세스의 응답 여부를 확인하며, 요청 중계와 감사 로그 저장은 아래 절차로 확인합니다.

### 환경변수 설정

프로젝트 루트에서 예시를 복사한 뒤 편집기로 `.env.docker`를 엽니다. Ubuntu 직접 실행에는 기존 `.env`를 계속 사용합니다. Compose 명령은 프로젝트 루트의 새 터미널에서 실행합니다. 셸에 내보낸 동일한 이름의 환경변수는 `--env-file` 값보다 우선합니다.

```bash
cp -n .env.docker.example .env.docker
chmod 600 .env.docker
```

| 항목 | 설정 |
| --- | --- |
| `GATEWAY_API_KEY` | 직접 생성한 키. HTTP 헤더에서 사용할 수 있도록 영문자, 숫자, `-`, `_` 등을 사용합니다. |
| `DB_PASSWORD` | Docker PostgreSQL 전용 비밀번호. 키와 별도로 생성하며, 영문자와 숫자로 구성된 긴 값을 사용하면 Compose 보간과 인용 처리를 피할 수 있습니다. |
| `DB_NAME`, `DB_USER` | 예시의 `aigw_docker_db`, `aigw_docker_user`를 사용하거나 최초 실행 전에 변경합니다. |
| `DLP_POLICY` | `block`(기본), `mask`, `allow` 중 선택합니다. |

Compose가 Gateway의 `LLM_API_URL`, `DB_HOST`, `DB_PORT`를 서비스 주소로 설정합니다. PostgreSQL은 빈 `postgres-data` 볼륨을 처음 초기화할 때 읽기 전용으로 마운트된 `schema.sql`을 실행해 `public.request_logs`를 만듭니다. 초기화 후 환경변수 파일에서 DB 이름, 사용자, 비밀번호를 바꿔도 볼륨에 저장된 DB 설정은 자동 갱신되지 않습니다. 변경이 필요하면 PostgreSQL에서 해당 설정도 함께 관리합니다.

### 시작 및 상태 확인

Ubuntu에서 직접 실행 중인 Gateway가 포트 8000을 사용하고 있으면 해당 Gateway를 먼저 종료합니다. Ubuntu의 PostgreSQL은 계속 실행해도 됩니다.

```bash
sudo docker compose --env-file .env.docker up -d --build --wait
sudo docker compose --env-file .env.docker ps
curl -fsS http://127.0.0.1:8000/health
```

`ps`에서 세 서비스가 `healthy`인지 확인합니다. 호스트 포트 매핑은 Gateway의 `127.0.0.1:8000`에만 표시됩니다. `/health`는 `{"status":"ok"}`를 반환합니다.

### Swagger UI에서 인증과 DLP 확인

1. 브라우저에서 `http://127.0.0.1:8000/docs`를 엽니다.
2. `POST /api/v1/chat`의 **Try it out**에서 `{"prompt":"안녕하세요"}`를 인증 없이 실행해 `401`을 확인합니다.
3. **Authorize**에서 `.env.docker`에 설정한 키를 입력한 뒤 같은 요청을 실행합니다. `200`, `[Mock LLM]` 응답, `security.action`의 `allow`를 확인합니다.
4. 기본 `block` 정책에서 `{"prompt":"lab-user@example.test"}`를 실행해 `403`과 `detail.security.action`의 `block`을 확인합니다.

### 감사 로그 조회와 볼륨 유지 검증

Swagger 요청을 보낸 뒤 PostgreSQL 컨테이너 안에서 아래 조회를 실행합니다. `200/allow`, `401/denied`, `403/block` 행과 그중 하나의 `request_id`를 확인합니다.

```bash
sudo docker compose --env-file .env.docker exec -T postgres sh -c \
  'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT request_id, created_at, auth_success, policy, action, status_code
FROM public.request_logs
ORDER BY created_at DESC
LIMIT 20;
SQL
```

같은 프로젝트 루트에서 컨테이너를 제거하고 재생성합니다. `down`은 named volume을 보존합니다.

```bash
sudo docker compose --env-file .env.docker down
sudo docker compose --env-file .env.docker up -d --build --wait
```

새 API 요청을 보내기 전에 위 SQL을 다시 실행해 앞서 확인한 `request_id`의 행이 남아 있는지 확인합니다. 서비스만 일시 정지할 때는 `sudo docker compose --env-file .env.docker stop`을 사용합니다. 컨테이너와 Compose 네트워크를 정리하며 데이터를 보존할 때는 위의 `down` 명령을 사용합니다.

### 로컬 실습 환경의 보안 범위

Gateway와 Mock LLM 간 통신 및 호스트의 Gateway 접속은 평문 HTTP를 사용합니다. 단일 API Key로 채팅 접근을 제어하며, Docker 관리 권한이 있는 사용자는 실행 중인 컨테이너의 환경변수에 접근할 수 있습니다. 초기화에 사용한 PostgreSQL 계정은 관리자 권한을 가지며 Gateway도 이 계정을 사용합니다. 실제 비밀 값은 런타임에 주입되고 이미지 빌드에는 필요한 Python 모듈과 의존성 목록만 전달됩니다. 이 구성은 로컬 실습용이며 운영 환경에는 TLS, 별도 비밀 관리, 최소 권한 DB 계정이 필요합니다.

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

## API 호출 예시 (Ubuntu 직접 실행)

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


### PostgreSQL 통합 테스트

테스트 전용 `aigw_test_db`를 준비합니다. 테스트 역할에는 해당 DB의 `public` 스키마에 테이블을 생성하고 감사 행을 삽입·조회·삭제할 수 있는 권한이 필요합니다. 아래에서 테스트 DB에 접속할 비밀번호를 직접 입력합니다. 기본 pytest 실행에서는 PostgreSQL 테스트를 건너뜁니다.

```bash
source aigw_env/bin/activate
read -rs -p '테스트 DB 비밀번호: ' DB_PASSWORD
printf '\n'
DB_HOST=127.0.0.1 DB_PORT=5432 DB_USER=aigw_user DB_PASSWORD="$DB_PASSWORD" \
  TEST_DB_NAME=aigw_test_db python -m pytest -q --postgres -m postgres
unset DB_PASSWORD
```

테스트는 `TEST_DB_NAME`이 `aigw_test_db`인 경우에만 진행합니다. 연결 대상을 이 이름으로 고정하고 스키마 초기화와 감사 로그 저장에 사용하는 연결에서 각각 `current_database()`를 확인합니다. 스키마를 두 번 실행해 재실행 가능 여부를 확인한 뒤, Mock LLM을 사용해 요청을 보내고 저장된 행을 검증합니다. 종료 시 테스트 요청의 UUID에 해당하는 행만 삭제합니다.

## 요청 감사 로그

`POST /api/v1/chat`의 미들웨어가 요청 시작 시 UUID와 UTC 시각을 만들고, 인증과 DLP 결과를 요청 상태에서 읽습니다. 응답 상태가 결정되면 경과 시간을 계산하고 `database.py`에 저장을 한 번 요청합니다. 예상치 못한 처리 예외도 `500/error`로 기록을 시도합니다. 인증 거부 처리에는 잘못된 JSON에 대한 기존 인증 확인 경로도 포함됩니다.

| 열 | PostgreSQL 타입 | 저장 내용 |
| --- | --- | --- |
| `request_id` | `UUID` | 서버에서 생성한 요청 ID이자 기본 키 |
| `created_at` | `TIMESTAMPTZ` | 요청 처리 시작 시각 |
| `auth_success` | `BOOLEAN` | 인증 성공은 `true`, 실패는 `false`, 미수행은 `NULL` |
| `policy` | `TEXT` | 실제 적용한 DLP 정책. 검사 결과가 없으면 `NULL` |
| `action` | `TEXT` | `allow`, `block`, `mask`, `denied`, `invalid`, `error` |
| `detected_types` | `TEXT[]` | 탐지 유형만 저장. 검사 후 탐지 없음은 빈 배열, 검사 결과 없음은 `NULL` |
| `status_code` | `INTEGER` | HTTP 응답 상태 코드 |
| `latency_ms` | `BIGINT` | 감사 DB 저장을 시작하기 전까지의 처리 시간(ms) |

LLM 오류에서는 `action=error`로 기록하고 이미 수행한 DLP 검사의 정책과 탐지 유형은 보존합니다. 감사 레코드는 위 표의 메타데이터로 구성되며 프롬프트, 민감정보 원본, API Key, DB 비밀번호, LLM 응답 원문을 담지 않습니다.

psycopg 3 비동기 연결에서 바인딩된 파라미터로 INSERT를 실행합니다. 연결 컨텍스트가 성공 시 커밋하고 실행 오류 시 롤백하며 연결을 닫습니다. 연결과 SQL 명령에 각각 2초 제한을 두고, 저장 작업에는 4초 타임아웃을 설정합니다. 응답 전 저장을 시도하므로 실제 클라이언트 대기에는 DB 처리 시간도 포함될 수 있습니다.

감사 기록은 **best-effort** 방식입니다. DB 접속이나 저장이 실패하면 민감정보와 DB 오류 상세를 제외한 고정 경고를 남기며, 기존 보안 정책과 HTTP 응답은 그대로 적용합니다. DB 장애나 프로세스 종료 등으로 감사 기록이 누락될 수 있습니다. 자동 재시도와 로그 보존 기간은 이 LAB 범위에 포함되지 않습니다.

### SQL 조회와 직접 검증

두 서버를 실행한 상태에서 API 호출 예시를 실행한 뒤 `.env`를 불러온 터미널에서 감사 메타데이터를 조회합니다.

```bash
psql -X -W -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -P null='NULL' -c '
SELECT request_id, created_at, auth_success, policy, action,
       detected_types, status_code, latency_ms
FROM public.request_logs
ORDER BY created_at DESC
LIMIT 20;'
```

정상 요청은 `200/allow`, 키를 생략한 요청은 `401/denied`, 빈 프롬프트는 `422/invalid`로 확인합니다. BLOCK과 MASK 예시에서는 각각 `403/block`, `200/mask`를 확인합니다. Mock LLM을 중지한 뒤 통과 가능한 요청을 보내면 `502/error`를 확인할 수 있습니다. 테스트별 요청은 위 통합 테스트에서 서비스 DB와 분리해 검증할 수 있습니다.
