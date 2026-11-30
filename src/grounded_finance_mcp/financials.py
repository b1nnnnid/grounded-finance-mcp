"""DART 주요계정 응답에서 핵심 수치를 고르고, 파생 지표는 코드로 계산한다.

LLM이 직접 나눗셈이나 증감률을 계산하지 않도록, 필요한 비율은 여기서 미리 만들어 둔다.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .dart_client import disclosure_url
from .ledger import won_kr

# 화면에 보여 줄 핵심 계정. DART 계정명이 회사마다 조금 달라 후보를 둔다.
KEY_ACCOUNTS = {
    "매출액": ["매출액", "수익(매출액)", "영업수익"],
    "영업이익": ["영업이익", "영업이익(손실)"],
    "당기순이익": ["당기순이익", "당기순이익(손실)"],
    "자산총계": ["자산총계"],
    "부채총계": ["부채총계"],
    "자본총계": ["자본총계"],
}


def parse_amount(raw: str | None) -> Decimal | None:
    """'1,234,567' -> Decimal(1234567). 비어 있거나 '-'면 None."""
    if raw is None:
        return None
    s = raw.replace(",", "").strip()
    if s in ("", "-"):
        return None
    try:
        return Decimal(s)
    except Exception:
        return None


def _round(v: Decimal, places: int = 1) -> Decimal:
    q = Decimal(1).scaleb(-places)
    return v.quantize(q, rounding=ROUND_HALF_UP)


def available_fs(rows: list[dict]) -> list[str]:
    return [f for f in ("CFS", "OFS") if any(r.get("fs_div") == f for r in rows)]


def pick_key_accounts(rows: list[dict], fs: str | None = None) -> dict:
    """fs를 지정하지 않으면 연결재무제표(CFS)를 우선 쓰고, 없으면 별도(OFS)를 쓴다."""
    avail = available_fs(rows)
    if fs not in avail:
        fs = avail[0] if avail else "CFS"
    rows = [r for r in rows if r.get("fs_div") == fs]
    picked = {}
    for label, names in KEY_ACCOUNTS.items():
        row = next((r for n in names for r in rows if r.get("account_nm") == n), None)
        if row is None:
            continue
        picked[label] = {
            "current": parse_amount(row.get("thstrm_amount")),
            "previous": parse_amount(row.get("frmtrm_amount")),
            "current_period": row.get("thstrm_nm"),
            "previous_period": row.get("frmtrm_nm"),
            "rcept_no": row.get("rcept_no"),
        }
    return {"fs_div": fs, "accounts": picked}


def derive_metrics(accounts: dict) -> dict:
    """영업이익률, 부채비율, 전년 대비 증감률을 코드로 계산한다(소수 첫째 자리 반올림, 단위 %)."""
    out = {}
    rev = accounts.get("매출액", {}).get("current")
    op = accounts.get("영업이익", {}).get("current")
    debt = accounts.get("부채총계", {}).get("current")
    equity = accounts.get("자본총계", {}).get("current")
    if rev and op is not None:
        out["영업이익률"] = _round(op / rev * 100)
    if equity and debt is not None:
        out["부채비율"] = _round(debt / equity * 100)
    for label in ("매출액", "영업이익", "당기순이익"):
        a = accounts.get(label)
        if a and a["current"] is not None and a["previous"]:
            out[f"{label} 전년 대비 증감률"] = _round((a["current"] - a["previous"]) / abs(a["previous"]) * 100)
    return out


def to_eok(v: Decimal) -> Decimal:
    """원 -> 억원(소수 첫째 자리 반올림). 읽기 편한 표시용."""
    return _round(v / Decimal(100_000_000))


def build_report(rows: list[dict], ledger, company: dict, year: int, report: str, fs: str | None = None) -> dict:
    """핵심 수치와 파생 지표를 만들고, 모든 숫자를 근거 장부(ledger)에 등록한다."""
    picked = pick_key_accounts(rows, fs)
    accounts = picked["accounts"]
    if not accounts:
        return {"ok": False, "message": "해당 기간의 주요계정 데이터가 없습니다."}
    rcept_no = next(iter(accounts.values()))["rcept_no"]
    source = {"company": company["corp_name"], "year": year, "report": report,
              "fs_div": picked["fs_div"], "rcept_no": rcept_no, "url": disclosure_url(rcept_no)}
    items = []
    for label, a in accounts.items():
        for which in ("current", "previous"):
            v = a[which]
            if v is None:
                continue
            period = a[f"{which}_period"]
            ev_id = ledger.add(f"{label}({period})", v, "원", source)
            items.append({"evidence_id": ev_id, "label": label, "period": period, "which": which,
                          "value": int(v), "amount_won": f"{v:,.0f}", "amount_eok": f"{to_eok(v):,}",
                          "amount_kr": won_kr(v)})
    metrics = []
    for label, v in derive_metrics(accounts).items():
        ev_id = ledger.add(label, v, "%", {**source, "calc": "코드로 계산"})
        metrics.append({"evidence_id": ev_id, "label": label, "percent": f"{v}", "value": float(v)})
    return {"ok": True, "source": source, "available_fs": available_fs(rows), "accounts": items, "metrics": metrics,
            "rule": "금액은 amount_kr 표기를, 비율은 percent에 %를 붙여 그대로 인용하세요. 직접 계산한 숫자는 검증에서 걸러집니다."}
