"""DART(금융감독원 전자공시) OpenAPI 클라이언트.

숫자는 이 모듈이 받아 온 원천 응답에서만 나온다. 가공은 financials.py가 코드로 한다.
DART_OFFLINE=1 이면 tests/fixtures 의 테스트용 가짜 응답을 읽는다(네트워크 없이 테스트하기 위함).
"""
from __future__ import annotations

import io
import json
import os
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from pathlib import Path

import httpx

BASE_URL = "https://opendart.fss.or.kr/api"
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
CACHE = ROOT / "data" / "cache"

# 보고서 코드 (DART 규격)
REPORT_CODES = {
    "annual": "11011",  # 사업보고서
    "half": "11012",  # 반기보고서
    "q1": "11013",  # 1분기보고서
    "q3": "11014",  # 3분기보고서
}


class DartError(Exception):
    """DART가 오류 상태를 돌려줬거나 호출에 실패한 경우."""


class DartClient:
    def __init__(self, api_key: str | None = None, offline: bool | None = None):
        self.api_key = api_key if api_key is not None else os.getenv("DART_API_KEY", "")
        if offline is None:
            offline = os.getenv("DART_OFFLINE", "0") == "1"
        self.offline = offline
        if not self.offline and not self.api_key:
            raise DartError("DART_API_KEY가 없습니다. .env 파일에 인증키를 넣거나 DART_OFFLINE=1로 실행하세요.")

    # ---- 저수준 호출 ----
    def _get_json(self, endpoint: str, params: dict) -> dict:
        if self.offline:
            path = FIXTURES / f"{endpoint}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            try:
                r = httpx.get(f"{BASE_URL}/{endpoint}.json",
                              params={"crtfc_key": self.api_key, **params}, timeout=15)
                r.raise_for_status()
                data = r.json()
            except httpx.HTTPError as e:
                raise DartError(f"DART 호출 실패: {e}") from e
        status = data.get("status")
        if status == "013":  # 조회된 데이터 없음
            return {"status": status, "list": []}
        if status != "000":
            raise DartError(f"DART 오류 {status}: {data.get('message')}")
        return data

    # ---- 회사 코드 ----
    def corp_codes(self) -> list[dict]:
        """상장사 회사 코드 목록. 온라인이면 한 번 내려받아 data/cache에 저장해 다시 부르지 않는다."""
        if self.offline:
            return json.loads((FIXTURES / "corp_codes.json").read_text(encoding="utf-8"))
        cache_file = CACHE / "corp_codes.json"
        if cache_file.exists():
            return json.loads(cache_file.read_text(encoding="utf-8"))
        try:
            r = httpx.get(f"{BASE_URL}/corpCode.xml", params={"crtfc_key": self.api_key}, timeout=60)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise DartError(f"회사 코드 내려받기 실패: {e}") from e
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            xml_bytes = z.read(z.namelist()[0])
        items = []
        for el in ET.fromstring(xml_bytes).iter("list"):
            stock = (el.findtext("stock_code") or "").strip()
            if stock:  # 상장사만
                items.append({"corp_code": el.findtext("corp_code").strip(),
                              "corp_name": el.findtext("corp_name").strip(),
                              "stock_code": stock})
        CACHE.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        return items

    def find_company(self, name: str) -> list[dict]:
        name = name.strip()
        if name.isdigit() and len(name) == 8:
            return [c for c in self.corp_codes() if c["corp_code"] == name]
        codes = self.corp_codes()
        exact = [c for c in codes if c["corp_name"] == name]
        if exact:
            return exact
        return [c for c in codes if name in c["corp_name"]][:10]

    # ---- 공시 ----
    def list_disclosures(self, corp_code: str, days: int = 30, page_count: int = 20) -> list[dict]:
        end = date.today()
        bgn = end - timedelta(days=days)
        data = self._get_json("list", {"corp_code": corp_code, "bgn_de": bgn.strftime("%Y%m%d"),
                                       "end_de": end.strftime("%Y%m%d"), "page_count": page_count})
        return data.get("list", [])

    def single_accounts(self, corp_code: str, year: int, report: str = "annual") -> list[dict]:
        if report not in REPORT_CODES:
            raise DartError(f"report는 {list(REPORT_CODES)} 중 하나여야 합니다.")
        data = self._get_json("fnlttSinglAcnt", {"corp_code": corp_code, "bsns_year": str(year),
                                                 "reprt_code": REPORT_CODES[report]})
        return data.get("list", [])


def disclosure_url(rcept_no: str) -> str:
    return f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
