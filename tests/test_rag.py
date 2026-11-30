import os
from pathlib import Path

import pytest
from grounded_finance_mcp.dart_client import DartClient
from grounded_finance_mcp.rag import (FilingRAG, HashEmbedder, MemoryStore, PgVectorStore, chunk_sections,
                                      load_eval_cases, parse_filing)

FIX = Path(__file__).parent / "fixtures"
COMPANY = {"corp_code": "00000001", "corp_name": "테스트전자"}


def test_parse_keeps_paths_and_drops_tables():
    secs = parse_filing((FIX / "document.xml").read_text(encoding="utf-8"))
    paths = [s.path for s in secs]
    assert "II. 사업의 내용 > 3. 원재료 및 생산설비" in paths
    assert not any("2,415,000" in s.text for s in secs)  # 표 안의 숫자는 색인하지 않는다


def test_chunking_respects_size():
    secs = parse_filing((FIX / "document.xml").read_text(encoding="utf-8"))
    chunks = chunk_sections(secs, size=80)
    assert all(len(c["content"]) < 250 for c in chunks)
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))


@pytest.fixture
def rag(tmp_path):
    r = FilingRAG(DartClient(offline=True), HashEmbedder(), MemoryStore(tmp_path / "store.json"))
    r.index_annual_report(COMPANY, 2025)
    return r


def test_index_and_search(rag):
    hits = rag.search("영업이익이 줄어든 이유", "00000001", k=3)
    assert any("영업실적 분석" in h["section"] for h in hits)
    assert hits[0]["url"].startswith("https://dart.fss.or.kr")


def test_evaluation_runs(rag):
    res = rag.evaluate(load_eval_cases(FIX / "rag_eval_fixture.json"), lambda name: COMPANY, k=3)
    assert res["cases"] == 6 and 0 <= res["hit_rate"] <= 1
    assert res["hit_rate"] >= 0.5  # 간이 임베딩으로도 절반 이상은 맞혀야 흐름이 정상


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="PostgreSQL(pgvector)이 있을 때만 실행")
def test_pgvector_store():
    store = PgVectorStore(os.environ["TEST_DATABASE_URL"], HashEmbedder.dim)
    r = FilingRAG(DartClient(offline=True), HashEmbedder(), store)
    info = r.index_annual_report(COMPANY, 2025)
    again = r.index_annual_report(COMPANY, 2025)  # 같은 보고서를 다시 색인해도 중복되지 않아야 한다
    docs = [d for d in store.documents() if d["rcept_no"] == info["rcept_no"]]
    assert docs[0]["chunks"] == again["chunks"]
    hits = r.search("환율 위험 관리", "00000001", k=2)
    assert "위험관리" in hits[0]["section"]
