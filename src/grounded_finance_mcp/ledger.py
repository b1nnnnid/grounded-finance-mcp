"""근거 장부(evidence ledger)와 숫자 대조 검증기.

도구가 돌려준 숫자는 모두 장부에 등록된다. LLM이 쓴 답변에서 숫자를 뽑아,
장부에 있는 값을 답변과 같은 자릿수로 반올림했을 때 일치하는지 확인한다(예: 3.45조 -> '3.5조'는 통과, '3.4조'는 실패). 장부에 없는 숫자는 '미검증'으로 돌려준다.

지원하는 표기: 1,234,567원 / 3,456억 원 / 2.3조 / 2조 3,456억 원 / 1,200만 원 / 12.5%
한계: 단위가 없는 숫자(예: 2024, 3개)는 검사하지 않고, 증가/감소 방향(부호)도 검사하지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

UNIT_VALUE = {"조": Decimal(10) ** 12, "억": Decimal(10) ** 8, "만": Decimal(10) ** 4, "원": Decimal(1)}
UNIT_ORDER = ["조", "억", "만", "원"]
TOKEN = re.compile(r"(-?\d[\d,]*(?:\.\d+)?)\s*(조|억|만|원|%)")


@dataclass
class Evidence:
    id: str
    label: str
    value: Decimal
    unit: str  # "원" 또는 "%"
    source: dict = field(default_factory=dict)


@dataclass
class Mention:
    raw: str
    value: Decimal
    unit: str  # "원" 또는 "%"
    scale: Decimal  # 표기에 쓴 가장 작은 단위(조, 억, 만, 원 또는 %=1)
    decimals: int  # 그 단위에서 쓴 소수 자릿수
    start: int = 0  # 답변 문자열 안의 위치(화면 강조 표시용)
    end: int = 0

    def matches(self, value: Decimal) -> bool:
        """원천 값을 답변과 같은 정밀도로 반올림했을 때 답변 숫자와 같으면 일치로 본다."""
        # '5.5% 감소'처럼 부호를 말로 쓰는 경우가 많아 절댓값으로 비교한다(한계: 증가/감소 방향은 검사하지 않음).
        q = Decimal(1).scaleb(-self.decimals)
        return (abs(value) / self.scale).quantize(q, ROUND_HALF_UP) == (abs(self.value) / self.scale).quantize(q, ROUND_HALF_UP)


class Ledger:
    def __init__(self):
        self._items: dict[str, Evidence] = {}

    def add(self, label: str, value: Decimal, unit: str, source: dict) -> str:
        ev_id = f"E{len(self._items) + 1}"
        self._items[ev_id] = Evidence(ev_id, label, Decimal(value), unit, source)
        return ev_id

    def items(self) -> list[Evidence]:
        return list(self._items.values())

    def clear(self) -> None:
        self._items.clear()


def _decimals(num: str) -> int:
    return len(num.split(".")[1]) if "." in num else 0


def extract_mentions(text: str) -> list[Mention]:
    """답변에서 단위가 붙은 숫자를 뽑는다. '2조 3,456억 원'처럼 이어진 단위는 하나로 합친다."""
    tokens = list(TOKEN.finditer(text))
    mentions: list[Mention] = []
    i = 0
    while i < len(tokens):
        m = tokens[i]
        num, unit = m.group(1), m.group(2)
        if unit == "%":
            v = Decimal(num.replace(",", ""))
            mentions.append(Mention(m.group(0), v, "%", Decimal(1), _decimals(num), m.start(), m.end()))
            i += 1
            continue
        # 금액: 단위가 큰 것부터 작은 것 순서로 공백만 사이에 두고 이어지면 합친다
        start, end = m.start(), m.end()
        total = Decimal(num.replace(",", "")) * UNIT_VALUE[unit]
        smallest, smallest_dec = unit, _decimals(num)
        j = i + 1
        while j < len(tokens):
            n = tokens[j]
            gap = text[end:n.start()]
            nunit = n.group(2)
            if gap.strip() or nunit == "%" or UNIT_ORDER.index(nunit) <= UNIT_ORDER.index(smallest):
                break
            total += Decimal(n.group(1).replace(",", "")) * UNIT_VALUE[nunit]
            smallest, smallest_dec = nunit, _decimals(n.group(1))
            end = n.end()
            j += 1
        # '3,456억 원'처럼 뒤에 붙는 '원'은 단위 표기일 뿐이므로 흡수한다
        tail = re.match(r"\s*원", text[end:])
        if tail and smallest != "원":
            end += tail.end()
        mentions.append(Mention(text[start:end], total, "원", UNIT_VALUE[smallest], smallest_dec, start, end))
        i = j
    return mentions


# 답변에서 숫자 바로 앞에 나오는 계정 이름 -> 근거 장부의 계정 이름
ACCOUNT_ALIASES = {
    "영업이익률": "영업이익률", "부채비율": "부채비율",
    "당기순이익": "당기순이익", "순이익": "당기순이익",
    "영업이익": "영업이익", "매출액": "매출액", "매출": "매출액",
    "자산총계": "자산총계", "자산": "자산총계", "부채총계": "부채총계", "부채": "부채총계",
    "자본총계": "자본총계", "자본": "자본총계",
}


def _clause(window: str) -> str:
    # 쉼표나 마침표로 절을 나누되, 6,059나 13.1처럼 숫자 안의 기호에서는 나누지 않는다
    return re.split(r"[,.](?!\d)|\n", window)[-1]


def account_in_context(window: str) -> str | None:
    """같은 절에서 숫자에 가장 가까이 나온 계정 이름을 찾는다(겹치면 긴 이름 우선: 영업이익률 > 영업이익)."""
    clause = _clause(window)
    best, best_key = None, (-1, -1)
    for alias, canonical in ACCOUNT_ALIASES.items():
        i = clause.rfind(alias)
        if i < 0:
            continue
        key = (i + len(alias), len(alias))
        if key > best_key:
            best, best_key = canonical, key
    return best


def _belongs(label: str, account: str) -> bool:
    if not label.startswith(account):
        return False
    return not (account == "영업이익" and label.startswith("영업이익률"))


def won_kr(value: Decimal) -> str:
    """원 단위 값을 '43조 6,011억 원'처럼 읽기 쉬운 표기로(억 미만 반올림). 검증기는 이 표기를 원천 값과 일치로 본다."""
    v = Decimal(value)
    sign = "-" if v < 0 else ""
    v = abs(v)
    if v < UNIT_VALUE["억"]:
        return f"{sign}{v:,.0f}원"
    eok_total = int((v / UNIT_VALUE["억"]).quantize(Decimal(1), ROUND_HALF_UP))
    jo, eok = divmod(eok_total, 10000)
    if jo == 0:
        return f"{sign}{eok:,}억 원"
    return f"{sign}{jo}조 {eok:,}억 원" if eok else f"{sign}{jo}조 원"


def _best_by_context(candidates: list[Evidence], window: str) -> Evidence:
    """같은 값이 여러 근거에 있을 때(예: 영업이익률 8.0%와 영업이익 증감률 -8.0%), 숫자 바로 앞 문맥에 근거 이름이 더 많이 나오는 쪽을 고른다."""
    window = _clause(window)  # 같은 절 안의 문맥만 본다

    def score(e: Evidence) -> int:
        if e.label in window:
            return 10
        words = [w for w in re.split(r"[\s()]+", e.label) if len(w) >= 2]
        s = sum(w in window for w in words)
        if "증감률" in e.label and any(k in window for k in ("전년", "대비", "늘", "줄", "증가", "감소")):
            s += 2
        return s
    return max(candidates, key=score)


def verify(text: str, ledger: Ledger) -> dict:
    verified, unverified = [], []
    for mention in extract_mentions(text):
        window = text[max(0, mention.start - 40):mention.start]
        candidates = [e for e in ledger.items() if e.unit == mention.unit and mention.matches(e.value)]
        span = {"text": mention.raw, "start": mention.start, "end": mention.end}
        account = account_in_context(window)
        reason = "원천 값에 없음"
        if account and candidates:
            same = [e for e in candidates if _belongs(e.label, account)]
            if not same:
                # 숫자는 원천 어딘가에 있지만, 문맥상 가리키는 계정의 값이 아니다
                others = ", ".join(sorted({e.label for e in candidates}))
                reason = f"문맥상 {account} 값인데 원천의 {account} 값과 다름(같은 숫자는 {others}에 있음)"
            candidates = same
        match = _best_by_context(candidates, window) if candidates else None
        if match:
            verified.append({**span, "evidence_id": match.id, "label": match.label,
                             "source_url": match.source.get("url"), "calc": match.source.get("calc")})
        else:
            unverified.append({**span, "reason": reason, "account": account})
    return {
        "passed": not unverified,
        "verified": verified,
        "unverified": unverified,
        "guide": "미검증 숫자는 원천 도구 결과에 없는 값입니다. 고치거나 빼고 다시 검사하세요." if unverified else "모든 숫자가 원천 값과 일치합니다.",
    }
