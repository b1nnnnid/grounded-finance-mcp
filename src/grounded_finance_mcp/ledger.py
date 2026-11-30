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
            mentions.append(Mention(m.group(0), v, "%", Decimal(1), _decimals(num)))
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
        mentions.append(Mention(text[start:end], total, "원", UNIT_VALUE[smallest], smallest_dec))
        i = j
    return mentions


def verify(text: str, ledger: Ledger) -> dict:
    verified, unverified = [], []
    for mention in extract_mentions(text):
        match = next((e for e in ledger.items()
                      if e.unit == mention.unit and mention.matches(e.value)), None)
        if match:
            verified.append({"text": mention.raw, "evidence_id": match.id, "label": match.label,
                             "source_url": match.source.get("url")})
        else:
            unverified.append({"text": mention.raw})
    return {
        "passed": not unverified,
        "verified": verified,
        "unverified": unverified,
        "guide": "미검증 숫자는 원천 도구 결과에 없는 값입니다. 고치거나 빼고 다시 검사하세요." if unverified else "모든 숫자가 원천 값과 일치합니다.",
    }
