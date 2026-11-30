import pytest
from fastapi.testclient import TestClient

from grounded_finance_mcp import api


@pytest.fixture(scope="module")
def c():
    api._state.clear()
    return TestClient(api.app)


def test_financials_and_trend(c):
    r = c.get("/api/financials", params={"company": "테스트전자", "year": 2025, "fs": "OFS"})
    assert r.status_code == 200 and r.json()["source"]["fs_div"] == "OFS"
    t = c.get("/api/trend", params={"company": "테스트전자", "end_year": 2025, "years": 3}).json()
    assert [p["year"] for p in t["points"]] == [2023, 2024, 2025]


def test_ambiguous_is_409_with_candidates(c):
    r = c.get("/api/financials", params={"company": "테스트", "year": 2025})
    assert r.status_code == 409 and len(r.json()["candidates"]) == 2


def test_disclosure_filter(c):
    r = c.get("/api/disclosures", params={"company": "테스트전자", "kind": "B"}).json()
    assert [d["title"] for d in r["disclosures"]] == ["주요사항보고서(자기주식취득결정)"]


def test_verify_spans(c):
    text = "매출액은 3조 4,500억 원이고 영업이익률은 9.0%입니다."
    r = c.post("/api/verify", json={"answer": text, "company": "테스트전자", "year": 2025}).json()
    assert [v["text"] for v in r["verified"]] == ["3조 4,500억 원"]
    assert [u["text"] for u in r["unverified"]] == ["9.0%"]


def test_rag_index_search_eval_and_ask(c):
    idx = c.post("/api/rag/index", json={"company": "테스트전자", "year": 2025}).json()
    assert idx["chunks"] > 0
    s = c.get("/api/rag/search", params={"q": "환율 위험", "company": "테스트전자", "k": 2}).json()
    assert "위험관리" in s["results"][0]["section"]
    e = c.post("/api/rag/eval", json={"k": 3}).json()
    assert e["cases"] == 6
    a = c.post("/api/ask", json={"question": "영업이익이 왜 줄었나요?", "company": "테스트전자", "year": 2025}).json()
    assert a["status"] == "passed" and a["retried"]
