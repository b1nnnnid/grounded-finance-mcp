"""DART(금융감독원 전자공시) OpenAPI 클라이언트.

숫자는 이 모듈이 받아 온 원천 응답에서만 나온다. 가공은 financials.py가 코드로 한다.
- 한 번 받은 응답은 data/cache/dart 에 저장해 다시 부르지 않는다(공시 목록만 1시간 뒤 갱신).
- DART_OFFLINE=1 이면 tests/fixtures 의 테스트용 가짜 응답을 읽는다(네트워크 없이 테스트하기 위함).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from pathlib import Path

import httpx

BASE_URL = "https://opendart.fss.or.kr/api"
ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
CACHE = Path(os.getenv("GFM_CACHE_DIR", ROOT / "data" / "cache"))

# 보고서 코드 (DART 규격)
REPORT_CODES = {
    "annual": "11011",  # 사업보고서
    "half": "11012",  # 반기보고서
    "q1": "11013",  # 1분기보고서
    "q3": "11014",  # 3분기보고서
}
# 공시 유형 (DART 규격)
DISCLOSURE_KINDS = {
    "A": "정기공시", "B": "주요사항보고", "C": "발행공시", "D": "지분공시",
    "E": "기타공시", "F": "외부감사관련", "G": "펀드공시", "H": "자산유동화", "I": "거래소공시", "J": "공정위공시",
}
LIST_TTL_SEC = 3600


class DartError(Exception):
    """DART가 오류 상태를 돌려줬거나 호출에 실패한 경우."""


def _offline_kind(report_nm: str) -> str:
    """오프라인 테스트용: 보고서 이름으로 공시 유형을 흉내 낸다(실제 API는 서버가 거른다)."""
    if any(k in report_nm for k in ("사업보고서", "반기보고서", "분기보고서")):
        return "A"
    if "주요사항" in report_nm:
        return "B"
    return "I"


class DartClient:
    def __init__(self, api_key: str | None = None, offline: bool | None = None):
        self.api_key = api_key if api_key is not None else os.getenv("DART_API_KEY", "")
        if offline is None:
            offline = os.getenv("DART_OFFLINE", "0") == "1"
        self.offline = offline
        if not self.offline and not self.api_key:
            raise DartError("DART_API_KEY가 없습니다. .env 파일에 인증키를 넣거나 DART_OFFLINE=1로 실행하세요.")

    # ---- 캐시 ----
    def _cache_path(self, endpoint: str, params: dict, ext: str) -> Path:
        key = hashlib.sha1(json.dumps([endpoint, params], sort_keys=True).encode()).hexdigest()[:16]
        return CACHE / "dart" / f"{endpoint}_{key}.{ext}"

    # ---- 저수준 호출 ----
    def _get_json(self, endpoint: str, params: dict, ttl: int | None = None) -> dict:
        if self.offline:
            year = params.get("bsns_year")
            path = FIXTURES / f"{endpoint}_{year}.json"
            if not year or not path.exists():
                path = FIXTURES / f"{endpoint}.json"
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            cache = self._cache_path(endpoint, params, "json")
            if cache.exists() and (ttl is None or time.time() - cache.stat().st_mtime < ttl):
                data = json.loads(cache.read_text(encoding="utf-8"))
            else:
                try:
                    r = httpx.get(f"{BASE_URL}/{endpoint}.json",
                                  params={"crtfc_key": self.api_key, **params}, timeout=15)
                    r.raise_for_status()
                    data = r.json()
                except httpx.HTTPError as e:
                    raise DartError(f"DART 호출 실패: {e}") from e
                if data.get("status") in ("000", "013"):
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        status = data.get("status")
        if status == "013":  # 조회된 데이터 없음
            return {"status": status, "list": []}
        if status != "000":
            raise DartError(f"DART 오류 {status}: {data.get('message')}")
        return data

    # ---- 회사 코드 ----
    def corp_codes(self) -> list[dict]:
        """상장사 회사 코드 목록. 온라인이면 한 번 내려받아 캐시에 저장해 다시 부르지 않는다."""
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
    def list_disclosures(self, corp_code: str, days: int = 30, kind: str | None = None,
                         page_count: int = 50) -> list[dict]:
        end = date.today()
        bgn = end - timedelta(days=days)
        params = {"corp_code": corp_code, "bgn_de": bgn.strftime("%Y%m%d"),
                  "end_de": end.strftime("%Y%m%d"), "page_count": page_count}
        if kind:
            params["pblntf_ty"] = kind
        rows = self._get_json("list", params, ttl=LIST_TTL_SEC).get("list", [])
        if self.offline and kind:
            rows = [r for r in rows if _offline_kind(r["report_nm"]) == kind]
        return rows

    def latest_annual_report(self, corp_code: str, year: int) -> dict | None:
        """해당 사업연도의 사업보고서(정정 포함 최신) 접수 정보를 찾는다. 보통 다음 해 3월에 제출된다."""
        if self.offline:
            rows = self._get_json("list", {}).get("list", [])
        else:
            params = {"corp_code": corp_code, "bgn_de": f"{year + 1}0101", "end_de": f"{year + 1}1231",
                      "pblntf_ty": "A", "page_count": 100}
            rows = self._get_json("list", params).get("list", [])
        hits = [r for r in rows if "사업보고서" in r["report_nm"] and f"{year}.12" in r["report_nm"]]
        return max(hits, key=lambda r: r["rcept_no"]) if hits else None

    def single_accounts(self, corp_code: str, year: int, report: str = "annual") -> list[dict]:
        if report not in REPORT_CODES:
            raise DartError(f"report는 {list(REPORT_CODES)} 중 하나여야 합니다.")
        data = self._get_json("fnlttSinglAcnt", {"corp_code": corp_code, "bsns_year": str(year),
                                                 "reprt_code": REPORT_CODES[report]})
        return data.get("list", [])

    # ---- 공시 원문 ----
    def document(self, rcept_no: str) -> str:
        """공시 원문(XML)을 문자열로 돌려준다. 원문은 바뀌지 않으므로 영구 캐시한다."""
        if self.offline:
            path = FIXTURES / f"document_{rcept_no}.xml"
            if not path.exists():
                path = FIXTURES / "document.xml"
            return path.read_text(encoding="utf-8")
        cache = CACHE / "dart" / f"document_{rcept_no}.xml"
        if cache.exists():
            return cache.read_text(encoding="utf-8")
        try:
            r = httpx.get(f"{BASE_URL}/document.xml",
                          params={"crtfc_key": self.api_key, "rcept_no": rcept_no}, timeout=60)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise DartError(f"공시 원문 내려받기 실패: {e}") from e
        if not r.content.startswith(b"PK"):  # zip이 아니면 오류 응답(JSON/XML)
            raise DartError(f"공시 원문을 받지 못했습니다: {r.text[:200]}")
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            # 본문이 가장 큰 파일이다(첨부 문서는 작다)
            name = max(z.namelist(), key=lambda n: z.getinfo(n).file_size)
            raw = z.read(name)
        for enc in ("utf-8", "euc-kr", "cp949"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", errors="ignore")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8")
        return text


def disclosure_url(rcept_no: str) -> str:
    return f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
