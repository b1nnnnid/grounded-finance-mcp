import pytest
from grounded_finance_mcp.core import AmbiguousCompany, Service
from grounded_finance_mcp.dart_client import DartClient


@pytest.fixture
def svc():
    return Service(DartClient(offline=True))


def test_trend_five_years(svc):
    t = svc.trend("테스트전자", 2025, 5)
    assert [p["year"] for p in t["points"]] == [2021, 2022, 2023, 2024, 2025]
    assert t["points"][-1]["매출액"] == 3_450_000_000_000
    assert t["points"][-1]["영업이익률"] == 8.0


def test_fs_switch(svc):
    cfs = svc.financials("테스트전자", 2025, fs="CFS")
    ofs = svc.financials("테스트전자", 2025, fs="OFS")
    assert cfs["source"]["fs_div"] == "CFS" and ofs["source"]["fs_div"] == "OFS"
    assert cfs["available_fs"] == ["CFS", "OFS"]
    rev = lambda r: next(a["value"] for a in r["accounts"] if a["label"] == "매출액" and a["which"] == "current")
    assert rev(cfs) != rev(ofs)


def test_verify_returns_spans_and_fresh_ledger(svc):
    text = "영업이익률은 8.0%이고 부채비율은 70.0%입니다."
    r = svc.verify_against(text, "테스트전자", 2025)
    ok, bad = r["verified"][0], r["unverified"][0]
    assert text[ok["start"]:ok["end"]] == "8.0%"
    assert text[bad["start"]:bad["end"]] == "70.0%"


def test_ambiguous(svc):
    with pytest.raises(AmbiguousCompany):
        svc.resolve("테스트")


def test_latest_annual_report(svc):
    r = svc.client.latest_annual_report("00000001", 2025)
    assert r["rcept_no"] == "20261020000003"  # 정정 보고서가 최신
