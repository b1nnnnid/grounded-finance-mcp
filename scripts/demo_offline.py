"""LLM 없이 설계 원칙을 보여 주는 데모. 기본은 테스트용 가짜 데이터(DART_OFFLINE=1)로 동작한다.

실제 회사로 보려면: .env에 DART_API_KEY를 넣고 DART_OFFLINE=0, 그리고
  python scripts/demo_offline.py 삼성전자 2025
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("DART_OFFLINE", "1")

from grounded_finance_mcp import server  # noqa: E402

company = sys.argv[1] if len(sys.argv) > 1 else "테스트전자"
year = int(sys.argv[2]) if len(sys.argv) > 2 else 2025

print(f"== 1. 원천 조회: {company} {year} 사업보고서 ==")
r = server.get_key_financials(company, year)
if not r["ok"]:
    print(r)
    sys.exit(1)
for a in r["accounts"]:
    print(f"  [{a['evidence_id']}] {a['label']}({a['period']}): {a['amount_won']}원 (약 {a['amount_eok']}억 원)")
print("== 2. 코드로 계산한 지표 ==")
for m in r["metrics"]:
    print(f"  [{m['evidence_id']}] {m['label']}: {m['percent']}%")
print("  출처:", r["source"]["url"])

metrics = {m["label"]: m["percent"] for m in r["metrics"]}
op_rate = metrics.get("영업이익률", "0")
answers = {
    "원천 값만 인용한 답변": f"{company}의 영업이익률은 {op_rate}%입니다.",
    "LLM이 숫자를 지어낸 답변": f"{company}의 영업이익률은 {float(op_rate) + 1.3:.1f}%이고, 시장 점유율은 23.5%입니다.",
}
print("== 3. 답변 숫자 대조 ==")
for name, text in answers.items():
    v = server.verify_answer(text)
    mark = "통과" if v["passed"] else "차단"
    print(f"  ({mark}) {name}: {text}")
    for u in v["unverified"]:
        print(f"      미검증 숫자: {u['text']}")
