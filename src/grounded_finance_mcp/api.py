"""웹 화면용 REST API (FastAPI). MCP 서버와 같은 core, rag, llm 모듈을 쓴다.

실행: grounded-finance-web  (기본 http://127.0.0.1:8000)
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from .dart_client import ROOT

load_dotenv(ROOT / ".env")

from fastapi import FastAPI, HTTPException, Query, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from .core import AmbiguousCompany, Service  # noqa: E402
from .dart_client import DartError  # noqa: E402

app = FastAPI(title="grounded-finance", version="0.2.0",
              description="공시 숫자는 원천에서, 설명은 LLM이. 답변 숫자는 원천과 대조한다.")

_state: dict = {}


def service() -> Service:
    if "service" not in _state:
        _state["service"] = Service.from_env()
    return _state["service"]


def rag():
    if "rag" not in _state:
        from .rag import get_rag
        try:
            _state["rag"] = get_rag()
        except Exception as e:  # DB 연결 실패, 키 없음 등
            raise HTTPException(503, f"원문 검색(RAG)을 준비하지 못했습니다: {type(e).__name__}: {e}") from e
    return _state["rag"]


@app.exception_handler(AmbiguousCompany)
async def _ambiguous(_: Request, e: AmbiguousCompany):
    return JSONResponse(status_code=409, content={"detail": str(e), "candidates": e.candidates})


@app.exception_handler(DartError)
async def _dart(_: Request, e: DartError):
    return JSONResponse(status_code=502, content={"detail": str(e)})


def _openai_message(e: Exception) -> str | None:
    """OpenAI 오류를 사람이 읽을 수 있는 원인으로 바꾼다. OpenAI 오류가 아니면 None."""
    try:
        import openai
    except ImportError:
        return None
    if isinstance(e, openai.AuthenticationError):
        return "OpenAI 인증 실패: .env의 OPENAI_API_KEY가 비었거나 잘못됐습니다."
    if isinstance(e, openai.RateLimitError):
        if "insufficient_quota" in str(e):
            return "OpenAI 크레딧 부족: platform.openai.com의 Billing에서 결제 수단과 크레딧을 확인하세요."
        return "OpenAI 호출 한도 초과: 잠시 뒤 다시 시도하세요."
    if isinstance(e, openai.NotFoundError):
        return f"OpenAI 모델을 찾지 못했습니다(LLM_MODEL, EMBEDDING_MODEL 확인): {e}"
    if isinstance(e, openai.APIConnectionError):
        return "OpenAI 서버에 연결하지 못했습니다. 네트워크나 방화벽을 확인하세요."
    if isinstance(e, openai.OpenAIError):
        return f"OpenAI 오류: {e}"
    return None


@app.exception_handler(Exception)
async def _unhandled(_: Request, e: Exception):
    """원인을 숨기지 않고 화면과 서버 로그에 남긴다(로컬 데모용)."""
    import logging
    import traceback
    msg = _openai_message(e)
    if msg:
        return JSONResponse(status_code=502, content={"detail": msg})
    logging.getLogger("grounded_finance").error("처리하지 못한 오류\n%s", traceback.format_exc())
    return JSONResponse(status_code=500, content={"detail": f"서버 오류 {type(e).__name__}: {e}"})


# ---------------------------------------------------------------- 조회

@app.get("/api/config")
def config():
    return {"offline": os.getenv("DART_OFFLINE", "0") == "1",
            "llm": os.getenv("LLM_PROVIDER", "openai"),
            "embedding": os.getenv("EMBEDDING_PROVIDER", "openai"),
            "vector_store": os.getenv("VECTOR_STORE", "pgvector"),
            "openai_key": bool(os.getenv("OPENAI_API_KEY"))}


@app.get("/api/companies")
def companies(q: str = Query(..., min_length=1)):
    return {"candidates": service().find_company(q)[:10]}


@app.get("/api/financials")
def financials(company: str, year: int, report: str = "annual", fs: str | None = None):
    return service().financials(company, year, report, fs)


@app.get("/api/trend")
def trend(company: str, end_year: int, years: int = Query(5, ge=2, le=10), fs: str | None = None):
    return service().trend(company, end_year, years, fs)


@app.get("/api/disclosures")
def disclosures(company: str, days: int = Query(30, ge=1, le=365), kind: str | None = None):
    return service().disclosures(company, days, kind or None)


# ---------------------------------------------------------------- 검증, 질의

class VerifyIn(BaseModel):
    answer: str = Field(..., max_length=5000)
    company: str
    year: int
    report: str = "annual"
    fs: str | None = None


@app.post("/api/verify")
def verify_answer(body: VerifyIn):
    return service().verify_against(body.answer, body.company, body.year, body.report, body.fs)


class AskIn(BaseModel):
    question: str = Field(..., max_length=1000)
    company: str | None = None
    year: int | None = None


@app.post("/api/ask")
def ask(body: AskIn):
    from .llm import Agent, make_llm
    try:
        llm = make_llm()
    except Exception as e:
        raise HTTPException(503, f"LLM을 준비하지 못했습니다: {e}") from e
    try:
        r = rag()
    except HTTPException:
        r = None  # 원문 검색 없이도 숫자 질의는 동작한다
    return Agent(service(), r, llm).ask(body.question, body.company, body.year)


# ---------------------------------------------------------------- RAG

class IndexIn(BaseModel):
    company: str
    year: int


@app.post("/api/rag/index")
def rag_index(body: IndexIn):
    target = service().resolve(body.company)
    return rag().index_annual_report(target, body.year)


@app.get("/api/rag/search")
def rag_search(q: str, company: str | None = None, k: int = Query(5, ge=1, le=20)):
    corp = service().resolve(company)["corp_code"] if company else None
    return {"results": rag().search(q, corp, k)}


@app.get("/api/rag/documents")
def rag_documents():
    return {"documents": rag().store.documents()}


class EvalIn(BaseModel):
    k: int = 3


@app.post("/api/rag/eval")
def rag_eval(body: EvalIn):
    from .rag import load_eval_cases
    path = None
    if os.getenv("DART_OFFLINE", "0") == "1":
        path = ROOT / "tests" / "fixtures" / "rag_eval_fixture.json"
    return rag().evaluate(load_eval_cases(path), service().resolve, body.k)


# ---------------------------------------------------------------- 정적 파일 (빌드한 웹 화면)

WEB_DIST = Path(os.getenv("GFM_WEB_DIST", ROOT / "web" / "dist"))
if (WEB_DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(WEB_DIST / "index.html")


def main() -> None:
    import uvicorn
    uvicorn.run("grounded_finance_mcp.api:app", host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
