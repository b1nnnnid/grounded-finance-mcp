# grounded-finance-mcp

상장사 공시를 설명하는 AI 서비스에서 **LLM이 숫자를 지어내지 못하게** 만든 프로젝트입니다.

- 금액은 **DART 원천 값**을 그대로 쓰고, 비율과 증감률은 **서버 코드**가 계산합니다.
- 이유와 배경은 **공시 원문 검색(RAG)**으로 찾은 문단을 출처와 함께 인용합니다.
- LLM은 이 근거를 받아 **설명만** 합니다.
- 답변 속 숫자는 **숫자 대조 검증기**가 원천 값과 비교합니다. 원천에 없는 숫자가 있으면 다시 쓰게 하고, 그래도 틀리면 답변을 보류합니다.

같은 기능을 **MCP 서버**(Claude Desktop 등 AI 앱에서 도구로 사용)와 **웹 화면**(FastAPI + React)으로 제공합니다.

## 구조

```mermaid
flowchart LR
    subgraph 사용
        W[웹 화면<br/>React + TypeScript]
        M[AI 앱<br/>Claude Desktop 등]
    end
    W -- REST --> A[FastAPI<br/>api.py]
    M -- MCP --> S[MCP 서버<br/>server.py]
    A --> C[core.py<br/>조회, 계산, 검증]
    S --> C
    A --> AG[llm.py<br/>질의 에이전트]
    AG --> C
    AG --> R
    S --> R[rag.py<br/>원문 검색]
    C --> D[(DART OpenAPI<br/>주요계정, 공시 목록)]
    R --> D2[(DART 공시 원문)]
    R --> V[(PostgreSQL + pgvector)]
    C --> L[ledger.py<br/>근거 장부, 숫자 대조]
```

| 모듈 | 역할 |
|---|---|
| `dart_client.py` | DART 호출과 응답 캐시(같은 조회는 다시 부르지 않음) |
| `financials.py` | 핵심 계정 추출(연결/별도), 영업이익률, 부채비율, 전년 대비 증감률 계산 |
| `ledger.py` | 도구가 돌려준 숫자를 근거 장부에 등록하고, 답변 숫자를 같은 자릿수로 반올림해 대조 |
| `core.py` | MCP와 웹이 함께 쓰는 서비스 계층. 장부는 호출하는 쪽이 넘김(MCP는 대화 단위, 웹은 요청 단위) |
| `rag.py` | 사업보고서 원문을 섹션별로 나누고(표 제외) 임베딩해 pgvector에 저장, 검색, 검색 평가 |
| `llm.py` | OpenAI 도구 호출 루프, 자동 숫자 검증, 1회 재작성, 실패 시 보류 |
| `api.py` | FastAPI REST API와 빌드한 웹 화면 서빙 |
| `server.py` | MCP 서버(도구 6개) |
| `web/` | React + TypeScript + Vite + Recharts 화면 |

## 화면

| 탭 | 내용 |
|---|---|
| 재무 요약 | 핵심 계정 표(원천 값), 코드로 계산한 지표와 계산식, 당기와 전기 막대 차트. 연도, 보고서 종류, 연결/별도 전환 |
| 추이 | 최근 3~7년 실적 선 차트, 영업이익률과 부채비율 차트, 연도별 표 |
| 공시 | 최근 공시 목록. 기간, 공시 유형, 제목으로 거르기 |
| 숫자 검증 | 문장을 붙여 넣으면 숫자마다 일치(초록 밑줄)와 원천에 없음(빨간 밑줄) 표시. 숫자를 누르면 근거 |
| AI 질의 | LLM 답변, 자동 검증 결과, 인용한 원문 문단, 도구 호출과 재작성 과정 |
| 원문 검색 | 사업보고서 색인, 벡터 검색 결과와 유사도, 검색 평가(적중률, MRR) |

## 실행

### 준비
1. [opendart.fss.or.kr](https://opendart.fss.or.kr)에서 DART 인증키를 발급합니다.
2. [platform.openai.com](https://platform.openai.com)에서 OpenAI API 키를 발급합니다(AI 질의와 임베딩에 사용).
3. `.env.example`을 `.env`로 복사하고 두 키를 넣습니다.

### 방법 1: Docker로 한 번에 실행 (권장)
```bash
docker compose up --build
```
http://localhost:8000 에서 화면이 열립니다. PostgreSQL(pgvector)과 앱이 함께 뜹니다.

### 방법 2: DB만 Docker, 앱은 로컬에서
```bash
docker compose up -d db
python -m venv myvenv && source myvenv/Scripts/activate   # Windows Git Bash
pip install -e ".[dev]"
grounded-finance-web
```
Docker가 없으면 `.env`에서 `VECTOR_STORE=memory`로 두면 파일에 저장하는 간이 저장소로 동작합니다.
`web/dist`에 빌드한 화면이 들어 있어 Node.js 없이도 화면이 뜹니다. 화면을 고칠 때만 `cd web && npm install && npm run dev`를 씁니다.

### 처음 써 볼 순서
1. 회사(예: 삼성전자)와 사업연도를 고르고 재무 요약, 추이, 공시 탭을 봅니다.
2. 원문 검색 탭에서 사업보고서를 색인합니다.
3. AI 질의 탭에서 "영업이익이 줄었다면 그 이유는?"처럼 묻습니다.
4. `data/rag_eval.json`의 회사를 색인한 회사로 맞추고, 원문 검색 탭에서 검색 평가를 실행합니다.

### MCP 서버를 Claude Desktop에 연결
`%APPDATA%\Claude\claude_desktop_config.json`에 추가한 뒤 Claude Desktop을 다시 시작합니다.
```json
{
  "mcpServers": {
    "grounded-finance": {
      "command": "<이 폴더>\\myvenv\\Scripts\\grounded-finance-mcp.exe"
    }
  }
}
```

### OpenAI 연결 점검
```bash
python scripts/check_openai.py
```
키를 어디서 읽었는지, 임베딩과 채팅 호출이 되는지, 실패하면 원인(인증, 크레딧 부족, 권한, 네트워크)을 보여 줍니다.

### 테스트
```bash
python -m pytest -q
```
테스트는 네트워크 없이 `tests/fixtures`의 가짜 데이터, 간이 임베딩, 가짜 LLM으로 돕니다.
pgvector 저장소 테스트는 `TEST_DATABASE_URL`을 지정했을 때만 실행됩니다.

## 설계에서 정한 것
- **숫자의 출처를 하나로:** 금액은 주요계정 API, 비율은 서버 계산만 씁니다. 원문 RAG는 서술 근거로만 쓰고, 원문의 표는 색인하지 않습니다.
- **검증 기준:** 원천 값을 답변과 같은 자릿수로 반올림해 같으면 일치입니다. 원천이 3,450,000,000,000원이면 `3조 4,500억 원`, `3.5조 원`은 일치하고 `3.4조 원`은 불일치입니다.
- **계정 문맥 대조:** 숫자 바로 앞에 나온 계정 이름(매출액, 영업이익 등)과 근거의 계정이 같아야 일치로 봅니다. "영업이익이 45조 원"처럼 다른 계정(당기순이익)의 값과 숫자만 같은 경우는 불일치로 처리합니다.
- **같은 값이 여러 근거에 있을 때:** 숫자 바로 앞 문맥에 나오는 계정 이름으로 근거를 고릅니다(예: 영업이익률 8.0%와 영업이익 증감률 -8.0%).
- **금액 표기:** 도구가 금액을 "43조 6,011억 원" 형태로도 넘기고, LLM은 이 표기를 그대로 쓰게 합니다. 실제 실행에서 LLM이 단위를 바꾸다 10배 틀린 사례가 있어 추가했습니다.
- **실패 처리:** 검증 실패 시 미검증 숫자의 이유와 원천 값 목록을 알려 주고 1회 재작성, 그래도 실패하면 답변을 내보내지 않고 보류합니다.
- **회사 특정:** 회사명이 여러 회사와 겹치면 추측하지 않고 후보를 돌려줍니다.

## 한계
- 단위가 없는 숫자(`2024`, `3개`)는 검사하지 않고, 증가와 감소 방향(부호)은 검사하지 않습니다.
- 사업연도가 12월에 끝나는 회사의 사업보고서만 색인 대상으로 찾습니다.
- 금융회사는 DART 계정 이름이 달라 일부 계정이 비어 나올 수 있습니다.
- 검색 평가는 직접 정한 질문과 정답 섹션 기준이며, 질문 수가 적습니다.
- `tests/fixtures`의 회사와 숫자는 테스트용 가짜 데이터입니다.
