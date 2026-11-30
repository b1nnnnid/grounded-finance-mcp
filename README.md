# grounded-finance-mcp

상장사 공시 숫자는 **DART 원천에서 그대로** 가져오고, LLM은 **설명만** 하게 만드는 작은 MCP 서버입니다.
LLM이 쓴 답변의 숫자를 원천 값과 대조하는 **숫자 대조 검증기**를 함께 둡니다.

## 왜 만들었나
금융 정보 서비스에서 LLM이 숫자를 그럴듯하게 틀리면 사용자는 그 숫자로 판단합니다.
그래서 역할을 나눴습니다.

| 역할 | 담당 |
|---|---|
| 금액 (매출액, 영업이익 등) | DART OpenAPI 원천 값을 그대로 |
| 비율과 증감률 (영업이익률, 부채비율, 전년 대비) | 서버 코드가 계산 |
| 용어와 배경 설명 | 직접 정리한 지식베이스(큐레이션, 벡터 검색 아님) |
| 문장으로 풀어 설명 | LLM |
| 답변 속 숫자가 원천에 있는지 확인 | 숫자 대조 검증기 (`verify_answer`) |

## 구조

```mermaid
flowchart LR
    U[사용자 질문] --> L[LLM 클라이언트<br/>Claude Desktop 등]
    L -- MCP 도구 호출 --> S[grounded-finance MCP 서버]
    S --> D[(DART OpenAPI<br/>공시, 주요계정)]
    S --> K[(지식베이스<br/>knowledge.json)]
    S --> C[파생 지표 계산<br/>financials.py]
    D --> G[근거 장부<br/>ledger.py]
    C --> G
    L -- 답변 초안 --> V[verify_answer]
    V -- 장부와 대조 --> G
    V -- 통과/미검증 숫자 --> L
```

## 도구

| 도구 | 하는 일 |
|---|---|
| `find_company(name)` | 회사명으로 DART 회사 코드 찾기 |
| `list_disclosures(company, days)` | 최근 공시 목록과 원문 링크 |
| `get_key_financials(company, year, report)` | 핵심 재무 수치(원천)와 코드로 계산한 지표. 모든 숫자를 근거 장부에 등록 |
| `search_knowledge(query)` | 공시 용어 설명, 뉴스 요약 검색 |
| `verify_answer(answer)` | 답변의 숫자를 근거 장부와 대조해 미검증 숫자를 돌려줌 |

검증 규칙: 원천 값을 답변과 같은 자릿수로 반올림했을 때 같으면 통과입니다.
예를 들어 원천이 3,450,000,000,000원이면 `3조 4,500억 원`, `3.5조 원`은 통과하고 `3.4조 원`은 차단됩니다.

## 실행 (Windows)

```powershell
cd <이 폴더>
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
copy .env.example .env      # .env를 열어 DART_API_KEY 입력
```

DART 인증키는 [opendart.fss.or.kr](https://opendart.fss.or.kr)에서 회원가입 후 무료로 발급합니다.

### 1) LLM 없이 데모
```powershell
python scripts\demo_offline.py                 # 테스트용 가짜 데이터
set DART_OFFLINE=0
python scripts\demo_offline.py 삼성전자 2025     # 실제 공시 데이터
```

### 2) 테스트
```powershell
python -m pytest -q
```

### 3) Claude Desktop에 연결
`%APPDATA%\Claude\claude_desktop_config.json`에 추가한 뒤 Claude Desktop을 다시 시작합니다.

```json
{
  "mcpServers": {
    "grounded-finance": {
      "command": "<이 폴더>\\.venv\\Scripts\\grounded-finance-mcp.exe"
    }
  }
}
```

질문 예: "삼성전자 2025년 사업보고서 기준 영업이익률과 부채비율을 알려 주고, 숫자는 검증해 줘."

## 지식베이스에 뉴스 추가
`data/knowledge.json`의 `news_template` 형식으로 `entries`에 넣습니다.
기사 본문은 복사하지 않고 제목, 언론사, 날짜, 링크와 직접 쓴 요약만 넣습니다. 숫자는 요약에 넣지 않습니다.

## 한계
- 단위가 없는 숫자(예: `2024`, `3개`)는 검사하지 않습니다. 서버 지침으로 숫자에 단위를 붙이게 합니다.
- 증가/감소 방향(부호)은 검사하지 않습니다. `5.5% 감소`를 `5.5% 증가`로 써도 숫자 자체는 통과합니다.
- 근거 장부는 서버 프로세스 메모리에 있어, 서버를 다시 시작하면 비워집니다.
- 지식베이스는 직접 고른 항목을 키워드로 찾는 방식이며, 벡터 검색(RAG)이 아닙니다.
- `tests/fixtures`의 회사와 숫자는 테스트용 가짜 데이터입니다.

## AI 도구 활용
이 저장소는 AI 코딩 도구(Claude)를 활용해 구현했습니다. 설계 원칙(숫자는 원천에서, 계산은 코드로, LLM은 설명만, 답변 숫자 대조)과 검증 기준은 작성자가 정했고, 실제 공시 데이터로 동작을 직접 확인했습니다.
