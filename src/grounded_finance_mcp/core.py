"""조회, 계산, 검증을 한곳에 모은 서비스 계층. MCP 서버와 웹 API가 함께 쓴다.

근거 장부(Ledger)는 호출하는 쪽이 넘긴다.
- MCP 서버: 대화(프로세스) 하나에 장부 하나
- 웹 API: 요청마다 새 장부
"""
from __future__ import annotations

from dataclasses import dataclass

from .dart_client import DISCLOSURE_KINDS, DartClient, DartError, disclosure_url
from .financials import build_report, derive_metrics, pick_key_accounts
from .ledger import Ledger, verify


class AmbiguousCompany(Exception):
    def __init__(self, candidates: list[dict]):
        super().__init__("회사를 하나로 특정하지 못했습니다.")
        self.candidates = candidates


@dataclass
class Service:
    client: DartClient

    @classmethod
    def from_env(cls) -> "Service":
        return cls(DartClient())

    # ---- 회사 ----
    def find_company(self, name: str) -> list[dict]:
        return self.client.find_company(name)

    def resolve(self, company: str) -> dict:
        found = self.client.find_company(company)
        if len(found) != 1:
            raise AmbiguousCompany(found)
        return found[0]

    # ---- 재무 ----
    def financials(self, company: str, year: int, report: str = "annual",
                   fs: str | None = None, ledger: Ledger | None = None) -> dict:
        target = self.resolve(company)
        rows = self.client.single_accounts(target["corp_code"], year, report)
        return build_report(rows, ledger if ledger is not None else Ledger(), target, year, report, fs)

    def trend(self, company: str, end_year: int, years: int = 5, fs: str | None = None) -> dict:
        """연도별 사업보고서의 당기 값으로 추이를 만든다. 데이터가 없는 연도는 건너뛴다."""
        target = self.resolve(company)
        points = []
        for y in range(end_year - years + 1, end_year + 1):
            try:
                rows = self.client.single_accounts(target["corp_code"], y, "annual")
            except DartError:
                continue
            picked = pick_key_accounts(rows, fs)
            acc = picked["accounts"]
            if not acc:
                continue
            point = {"year": y, "fs_div": picked["fs_div"]}
            for label in ("매출액", "영업이익", "당기순이익"):
                v = acc.get(label, {}).get("current")
                point[label] = int(v) if v is not None else None
            m = derive_metrics(acc)
            point["영업이익률"] = float(m["영업이익률"]) if "영업이익률" in m else None
            point["부채비율"] = float(m["부채비율"]) if "부채비율" in m else None
            points.append(point)
        return {"company": target["corp_name"], "points": points}

    # ---- 공시 ----
    def disclosures(self, company: str, days: int = 30, kind: str | None = None) -> dict:
        target = self.resolve(company)
        rows = self.client.list_disclosures(target["corp_code"], days=days, kind=kind)
        return {"company": target["corp_name"], "kinds": DISCLOSURE_KINDS,
                "disclosures": [{"date": r["rcept_dt"], "title": r["report_nm"].strip(),
                                 "filer": r.get("flr_nm"), "rcept_no": r["rcept_no"],
                                 "url": disclosure_url(r["rcept_no"])} for r in rows]}

    # ---- 검증 ----
    def verify_against(self, answer: str, company: str, year: int, report: str = "annual",
                       fs: str | None = None) -> dict:
        """웹 화면용: 해당 회사, 연도의 원천 값으로 새 장부를 만들어 답변을 검증한다."""
        ledger = Ledger()
        fin = self.financials(company, year, report, fs, ledger)
        result = verify(answer, ledger)
        result["source"] = fin.get("source")
        return result
