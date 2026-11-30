"""직접 골라 정리한 지식베이스(data/knowledge.json) 검색.

벡터 임베딩 검색이 아니라, 정리해 둔 항목을 키워드로 찾는 큐레이션 방식이다.
지식베이스의 내용은 용어 설명과 뉴스 요약 같은 '설명용 근거'이고, 금액과 비율의 근거로는 쓰지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path

KB_PATH = Path(__file__).resolve().parents[2] / "data" / "knowledge.json"


def load(path: Path = KB_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["entries"]


def search(query: str, top_k: int = 3, path: Path = KB_PATH) -> list[dict]:
    terms = [t for t in query.replace(",", " ").split() if len(t) >= 2]
    scored = []
    for e in load(path):
        title = e.get("title", "")
        keys = " ".join(e.get("keywords", []))
        body = e.get("body", "")
        score = 0
        for t in terms:
            score += 3 * (t in title) + 2 * (t in keys) + (t in body)
        if score:
            scored.append((score, e))
    scored.sort(key=lambda x: -x[0])
    return [e for _, e in scored[:top_k]]
