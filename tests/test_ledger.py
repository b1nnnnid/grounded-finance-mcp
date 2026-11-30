from decimal import Decimal
from grounded_finance_mcp.ledger import Ledger, extract_mentions, verify


def values(text):
    return [(m.raw, m.value, m.unit) for m in extract_mentions(text)]


def test_extract_korean_units():
    got = values("매출은 3조 4,500억 원, 영업이익은 2,760억 원이고 이익률은 8.0%입니다. 2025년 기준.")
    assert got[0][1] == Decimal("3450000000000") and got[0][2] == "원"
    assert got[1][1] == Decimal("276000000000")
    assert got[2] == ("8.0%", Decimal("8.0"), "%")
    assert len(got) == 3  # 2025년은 금액이 아니므로 제외


def test_extract_plain_won_and_decimal_jo():
    got = values("자산총계 5,200,000,000,000원, 약 5.2조원")
    assert got[0][1] == Decimal("5200000000000")
    assert got[1][1] == Decimal("5.2") * 10**12


def test_verify_passes_with_rounded_display():
    lg = Ledger()
    lg.add("매출액", Decimal("3450000000000"), "원", {"url": "u"})
    lg.add("영업이익률", Decimal("8.0"), "%", {"url": "u"})
    r = verify("매출액은 약 3.5조 원(3조 4,500억 원)이고 영업이익률은 8.0%입니다.", lg)
    assert r["passed"], r


def test_verify_catches_made_up_number():
    lg = Ledger()
    lg.add("영업이익", Decimal("276000000000"), "원", {"url": "u"})
    r = verify("영업이익은 2,760억 원으로, 전년보다 15% 늘었습니다.", lg)
    assert not r["passed"]
    assert [u["text"] for u in r["unverified"]] == ["15%"]


def test_precision_is_respected():
    lg = Ledger()
    lg.add("매출액", Decimal("3450000000000"), "원", {})
    # 3.4조는 표기 정밀도(±0.05조) 밖이므로 실패해야 한다
    assert not verify("매출액 3.4조 원", lg)["passed"]


def test_decrease_written_in_words():
    lg = Ledger()
    lg.add("당기순이익 전년 대비 증감률", Decimal("-5.5"), "%", {})
    assert verify("당기순이익은 전년보다 5.5% 줄었습니다.", lg)["passed"]


def test_same_value_prefers_context():
    lg = Ledger()
    lg.add("영업이익률", Decimal("8.0"), "%", {})
    lg.add("영업이익 전년 대비 증감률", Decimal("-8.0"), "%", {})
    r = verify("영업이익은 전년 대비 8.0% 줄었고, 영업이익률은 8.0%입니다.", lg)
    assert [v["label"] for v in r["verified"]] == ["영업이익 전년 대비 증감률", "영업이익률"]


def test_number_of_other_account_is_rejected():
    lg = Ledger()
    lg.add("영업이익(제 57 기)", Decimal("43601051000000"), "원", {})
    lg.add("당기순이익(제 57 기)", Decimal("45206805000000"), "원", {})
    r = verify("영업이익은 43조 6,011억 원입니다. 일부 보도에서는 영업이익이 45조 원을 넘었다고 전했습니다.", lg)
    assert [v["text"] for v in r["verified"]] == ["43조 6,011억 원"]
    bad = r["unverified"][0]
    assert bad["text"] == "45조 원" and "당기순이익" in bad["reason"]


def test_unit_error_is_rejected():
    lg = Ledger()
    lg.add("영업이익(제 57 기)", Decimal("43601051000000"), "원", {})
    assert not verify("영업이익은 43,601억 원입니다.", lg)["passed"]  # 실제 실행에서 LLM이 낸 10배 단위 오류


def test_won_kr_format_round_trips():
    from grounded_finance_mcp.ledger import won_kr
    lg = Ledger()
    for v in ["43601051000000", "333605938000000", "276000000000", "99999990000000"]:
        lg.add("x", Decimal(v), "원", {})
        assert verify(f"값은 {won_kr(Decimal(v))}입니다.", lg)["passed"], won_kr(Decimal(v))


def test_clause_is_not_split_inside_numbers():
    lg = Ledger()
    lg.add("매출액(제 57 기)", Decimal("333605938000000"), "원", {})
    lg.add("매출액 전년 대비 증감률", Decimal("10.9"), "%", {})
    lg.add("영업이익 전년 대비 증감률", Decimal("10.9"), "%", {})
    r = verify("매출액은 333조 6,059억 원으로 전년 대비 10.9% 늘었습니다.", lg)
    assert r["passed"] and r["verified"][1]["label"] == "매출액 전년 대비 증감률"
