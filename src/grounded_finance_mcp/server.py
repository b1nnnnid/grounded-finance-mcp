"""grounded-finance MCP 서버.

설계 원칙
1. 숫자는 원천(DART)에서 그대로 가져온다.
2. 비율과 증감률은 코드로 계산한다. LLM은 계산하지 않는다.
3. LLM은 도구 결과와 지식베이스의 근거를 받아 설명만 한다.
4. 답변의 숫자는 verify_answer로 원천 값과 대조한 뒤 내보낸다.
"""
from __future__ import annotations

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

from . import knowledge
from .dart_client import ROOT, DartClient, DartError, disclosure_url
from .financials import build_report
from .ledger import Ledger, verify

load_dotenv(ROOT / ".env")

INSTRUCTIONS = """이 서버는 상장사 공시 숫자를 DART 원천에서 그대로 가져오고, 당신(LLM)은 설명만 하도록 설계되었습니다.
반드시 지킬 규칙:
1. 금액과 비율은 get_key_financials가 돌려준 값만 인용하세요. 직접 나누거나 빼서 새 숫자를 만들지 마세요.
2. 숫자에는 항상 단위(원, 억 원, 조 원, %)를 붙이세요.
3. 용어나 배경 설명이 필요하면 search_knowledge 결과를 근거로 쓰고 출처를 밝히세요.
4. 답변을 사용자에게 보내기 전에 verify_answer로 숫자를 검사하세요. 미검증 숫자가 있으면 고치거나 빼고 다시 검사하세요.
5. 답변 끝에 공시 원문 링크를 붙이세요."""

mcp = MCPServer(name="grounded-finance", instructions=INSTRUCTIONS, version="0.1.0")
ledger = Ledger()
_client: DartClient | None = None


def client() -> DartClient:
    global _client
    if _client is None:
        _client = DartClient()
    return _client


def _resolve(company: str) -> dict | list[dict]:
    """회사명 또는 8자리 회사 코드를 하나의 회사로 확정한다. 후보가 여러 개면 목록을 돌려준다."""
    found = client().find_company(company)
    if len(found) == 1:
        return found[0]
    return found


@mcp.tool()
def find_company(name: str) -> dict:
    """회사명으로 상장사의 DART 회사 코드를 찾습니다."""
    try:
        found = client().find_company(name)
    except DartError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": bool(found), "candidates": found[:10]}


@mcp.tool()
def list_disclosures(company: str, days: int = 30) -> dict:
    """최근 N일 동안 회사가 낸 공시 목록을 원문 링크와 함께 돌려줍니다."""
    try:
        target = _resolve(company)
        if isinstance(target, list):
            return {"ok": False, "message": "회사를 하나로 특정하지 못했습니다. 후보 중에서 골라 주세요.", "candidates": target}
        rows = client().list_disclosures(target["corp_code"], days=days)
    except DartError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "company": target["corp_name"], "count": len(rows),
            "disclosures": [{"date": r["rcept_dt"], "title": r["report_nm"].strip(),
                             "filer": r.get("flr_nm"), "url": disclosure_url(r["rcept_no"])} for r in rows]}


@mcp.tool()
def get_key_financials(company: str, year: int, report: str = "annual") -> dict:
    """사업/반기/분기보고서의 핵심 재무 수치(매출액, 영업이익, 당기순이익, 자산, 부채, 자본)를 원천 값 그대로 돌려줍니다.
    영업이익률, 부채비율, 전년 대비 증감률은 서버가 코드로 계산해 함께 돌려줍니다.
    report: annual(사업보고서), half(반기), q1(1분기), q3(3분기)"""
    try:
        target = _resolve(company)
        if isinstance(target, list):
            return {"ok": False, "message": "회사를 하나로 특정하지 못했습니다. 후보 중에서 골라 주세요.", "candidates": target}
        rows = client().single_accounts(target["corp_code"], year, report)
    except DartError as e:
        return {"ok": False, "message": str(e)}
    return build_report(rows, ledger, target, year, report)


@mcp.tool()
def search_knowledge(query: str) -> dict:
    """직접 정리한 지식베이스에서 공시 용어 설명과 뉴스 요약을 찾습니다. 금액이나 비율의 근거로는 쓰지 마세요."""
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
