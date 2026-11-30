"""grounded-finance MCP 서버.

설계 원칙
1. 숫자는 원천(DART)에서 그대로 가져온다.
2. 비율과 증감률은 코드로 계산한다. LLM은 계산하지 않는다.
3. 서술 근거는 공시 원문 검색(RAG)과 직접 정리한 지식베이스에서 가져오고 출처를 밝힌다.
4. 답변의 숫자는 verify_answer로 원천 값과 대조한 뒤 내보낸다.
"""
from __future__ import annotations

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

from .dart_client import ROOT

load_dotenv(ROOT / ".env")

from . import knowledge  # noqa: E402
from .core import AmbiguousCompany, Service  # noqa: E402
from .dart_client import DartError  # noqa: E402
from .ledger import Ledger, verify  # noqa: E402

INSTRUCTIONS = """이 서버는 상장사 공시 숫자를 DART 원천에서 그대로 가져오고, 당신(LLM)은 설명만 하도록 설계되었습니다.
반드시 지킬 규칙:
1. 금액과 비율은 get_key_financials가 돌려준 값만 인용하세요. 직접 나누거나 빼서 새 숫자를 만들지 마세요.
2. 숫자에는 항상 단위(원, 억 원, 조 원, %)를 붙이세요.
3. 이유나 배경은 search_filings(공시 원문) 결과를 근거로 쓰고 출처를 밝히세요. 원문 속 숫자는 인용하지 마세요.
4. 답변을 사용자에게 보내기 전에 verify_answer로 숫자를 검사하세요. 미검증 숫자가 있으면 고치거나 빼고 다시 검사하세요.
5. 답변 끝에 공시 원문 링크를 붙이세요."""

mcp = MCPServer(name="grounded-finance", instructions=INSTRUCTIONS, version="0.2.0")
ledger = Ledger()  # MCP 연결(대화) 하나 동안 유지되는 근거 장부
_service: Service | None = None


def service() -> Service:
    global _service
    if _service is None:
        _service = Service.from_env()
    return _service


def _guard(fn):
    try:
        return fn()
    except AmbiguousCompany as e:
        return {"ok": False, "message": str(e) + " 후보 중에서 골라 주세요.", "candidates": e.candidates}
    except DartError as e:
        return {"ok": False, "message": str(e)}


@mcp.tool()
def find_company(name: str) -> dict:
    """회사명으로 상장사의 DART 회사 코드를 찾습니다."""
    return _guard(lambda: {"ok": True, "candidates": service().find_company(name)[:10]})


@mcp.tool()
def list_disclosures(company: str, days: int = 30, kind: str | None = None) -> dict:
    """최근 N일 동안 회사가 낸 공시 목록을 원문 링크와 함께 돌려줍니다. kind: A(정기), B(주요사항), I(거래소) 등"""
    return _guard(lambda: {"ok": True, **service().disclosures(company, days, kind)})


@mcp.tool()
def get_key_financials(company: str, year: int, report: str = "annual") -> dict:
    """사업/반기/분기보고서의 핵심 재무 수치(매출액, 영업이익, 당기순이익, 자산, 부채, 자본)를 원천 값 그대로 돌려줍니다.
    영업이익률, 부채비율, 전년 대비 증감률은 서버가 코드로 계산해 함께 돌려줍니다.
    report: annual(사업보고서), half(반기), q1(1분기), q3(3분기)"""
    return _guard(lambda: service().financials(company, year, report, ledger=ledger))


@mcp.tool()
def search_filings(query: str, company: str | None = None, k: int = 4) -> dict:
    """색인해 둔 공시 원문(사업보고서 본문)에서 질문과 관련된 문단을 찾습니다. 이유와 배경 설명의 근거로 쓰세요."""
    from .rag import get_rag  # 무거운 의존성은 필요할 때만 불러온다

    def run():
        corp = service().resolve(company)["corp_code"] if company else None
        return {"ok": True, "results": get_rag().search(query, corp_code=corp, k=k)}
    return _guard(run)


@mcp.tool()
def search_knowledge(query: str) -> dict:
    """직접 정리한 지식베이스에서 공시 용어 설명을 찾습니다. 금액이나 비율의 근거로는 쓰지 마세요."""
    hits = knowledge.search(query)
    return {"ok": bool(hits), "results": hits,
            "note": "설명용 근거입니다. 금액과 비율은 get_key_financials 값만 인용하세요."}


@mcp.tool()
def verify_answer(answer: str) -> dict:
    """사용자에게 보낼 답변 초안의 숫자를, 이번 대화에서 도구가 돌려준 원천 값과 대조합니다."""
    return verify(answer, ledger)


def main() -> None:
    mcp.run("stdio")


if __name__ == "__main__":
    main()
