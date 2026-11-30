from grounded_finance_mcp import server


def setup_function():
    server.ledger.clear()


def test_find_company_exact_and_partial():
    assert server.find_company("테스트전자")["candidates"][0]["corp_code"] == "00000001"
    assert len(server.find_company("테스트")["candidates"]) == 2


def test_ambiguous_company_is_not_guessed():
    r = server.get_key_financials("테스트", 2025)
    assert r["ok"] is False and len(r["candidates"]) == 2


def test_key_financials_uses_cfs_and_code_metrics():
    r = server.get_key_financials("테스트전자", 2025)
    assert r["ok"] and r["source"]["fs_div"] == "CFS"
    labels = {m["label"]: m["percent"] for m in r["metrics"]}
    assert labels["영업이익률"] == "8.0"          # 276,000 / 3,450,000
    assert labels["부채비율"] == "66.7"           # 2,080,000 / 3,120,000
    assert labels["매출액 전년 대비 증감률"] == "15.0"
    assert labels["영업이익 전년 대비 증감률"] == "-8.0"
    assert r["source"]["url"].endswith("20260315000010")


def test_end_to_end_verify():
    server.get_key_financials("테스트전자", 2025)
    good = "테스트전자의 2025년 연결 매출액은 3조 4,500억 원으로 전년 대비 15.0% 늘었고, 영업이익률은 8.0%입니다."
    bad = "테스트전자의 영업이익은 3,100억 원이고 영업이익률은 9.2%입니다."
    assert server.verify_answer(good)["passed"]
    r = server.verify_answer(bad)
    assert not r["passed"] and len(r["unverified"]) == 2


def test_disclosures_have_links():
    r = server.list_disclosures("테스트전자")
    assert len(r["disclosures"]) == 5 and r["disclosures"][0]["url"].startswith("https://dart.fss.or.kr")
    assert len(server.list_disclosures("테스트전자", kind="A")["disclosures"]) == 3


def test_knowledge_search():
    r = server.search_knowledge("부채비율 뜻")
    assert r["results"][0]["id"] == "T7"
