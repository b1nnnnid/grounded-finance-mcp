"""LLM 질의 에이전트: LLM이 도구로 원천 숫자와 원문 근거를 받아 답하고, 서버가 답변 숫자를 자동 검증한다.

흐름
1. LLM이 도구를 호출한다(재무 수치, 공시 목록, 원문 검색, 용어 검색).
2. 도구가 돌려준 숫자는 이번 질문 전용 근거 장부에 등록된다.
3. LLM이 답변을 쓰면 서버가 숫자를 대조한다.
4. 미검증 숫자가 있으면 그 숫자를 알려 주고 한 번 다시 쓰게 한다.
5. 그래도 실패하면 답변을 보류(blocked)하고, 초안과 미검증 숫자만 보여 준다.

LLM_PROVIDER: openai(기본, gpt-4o-mini) | scripted(오프라인 테스트용 가짜 LLM)
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from . import knowledge
from .core import AmbiguousCompany, Service
from .dart_client import DartError
from .ledger import Ledger, verify, won_kr

SYSTEM_PROMPT = """당신은 상장사 공시를 설명하는 도우미입니다. 다음 규칙을 반드시 지키세요.
1. 금액과 비율은 get_key_financials 결과에 있는 값만 쓰세요. 직접 계산하거나 추정한 숫자를 쓰지 마세요.
2. 금액은 도구 결과의 amount_kr 표기(예: 43조 6,011억 원)를 그대로 옮겨 쓰고, 비율은 percent 값에 %를 붙이세요. 단위를 바꿔 쓰지 마세요.
3. 이유와 배경은 search_filings로 찾은 공시 원문을 근거로 쓰고, 문장 끝에 [C1]처럼 인용 번호를 붙이세요. 원문에 없는 이유를 지어내지 마세요.
4. 원문 문단 속 숫자는 인용하지 마세요. 숫자는 1번 규칙을 따릅니다.
5. 근거가 부족하면 모른다고 답하세요.
6. 한국어로 4~6문장 안에서 답하세요."""

TOOLS = [
    {"type": "function", "function": {
        "name": "get_key_financials",
        "description": "상장사 핵심 재무 수치(원천 값)와 코드로 계산한 영업이익률, 부채비율, 전년 대비 증감률",
        "parameters": {"type": "object", "properties": {
            "company": {"type": "string", "description": "회사명"},
            "year": {"type": "integer", "description": "사업연도"},
            "report": {"type": "string", "enum": ["annual", "half", "q1", "q3"]}},
            "required": ["company", "year"]}}},
    {"type": "function", "function": {
        "name": "search_filings",
        "description": "색인한 공시 원문(사업보고서 본문)에서 질문과 관련된 문단 검색. 이유와 배경 설명의 근거",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}, "company": {"type": "string"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "list_disclosures",
        "description": "최근 공시 목록",
        "parameters": {"type": "object", "properties": {
            "company": {"type": "string"}, "days": {"type": "integer"}}, "required": ["company"]}}},
    {"type": "function", "function": {
        "name": "search_knowledge",
        "description": "공시 용어 설명 검색",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
]


@dataclass
class Reply:
    content: str | None
    tool_calls: list[dict] = field(default_factory=list)  # [{"id", "name", "arguments"(dict)}]


class OpenAIChat:
    def __init__(self, model: str | None = None):
        from openai import OpenAI
        self.client = OpenAI()
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.name = self.model

    def chat(self, messages: list[dict], tools: list[dict]) -> tuple[Reply, dict]:
        res = self.client.chat.completions.create(model=self.model, messages=messages, tools=tools, temperature=0)
        msg = res.choices[0].message
        calls = [{"id": c.id, "name": c.function.name, "arguments": json.loads(c.function.arguments or "{}")}
                 for c in (msg.tool_calls or [])]
        raw = {"role": "assistant", "content": msg.content,
               **({"tool_calls": [{"id": c.id, "type": "function",
                                   "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                  for c in msg.tool_calls]} if msg.tool_calls else {})}
        return Reply(msg.content, calls), raw


class ScriptedChat:
    """오프라인 테스트용 가짜 LLM. 정해진 순서로 도구를 부르고, 첫 초안에는 일부러 지어낸 숫자를 하나 넣는다.
    재작성 요청을 받으면 그 숫자를 뺀다. 검증과 재작성 흐름을 네트워크 없이 확인하기 위한 것이다."""
    name = "scripted(오프라인 테스트)"

    def __init__(self, company: str = "테스트전자", year: int = 2025):
        self.company, self.year, self.step = company, year, 0

    def chat(self, messages: list[dict], tools: list[dict]) -> tuple[Reply, dict]:
        self.step += 1
        question = next(m["content"] for m in messages if m["role"] == "user").split("\n(화면에서")[0]
        if self.step == 1:
            calls = [{"id": "t1", "name": "get_key_financials", "arguments": {"company": self.company, "year": self.year}},
                     {"id": "t2", "name": "search_filings", "arguments": {"query": question, "company": self.company}}]
            return Reply(None, calls), {"role": "assistant", "content": None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}
                for c in calls]}
        fin = json.loads(next(m["content"] for m in messages if m.get("tool_call_id") == "t1"))
        metrics = {m["label"]: m["percent"] for m in fin.get("metrics", [])}
        op = next((a["amount_eok"] for a in fin.get("accounts", []) if a["label"] == "영업이익" and a["which"] == "current"), None)
        retry = any(m["role"] == "user" and "원천 도구 결과에 없습니다" in m["content"] for m in messages)
        text = (f"{self.company}의 {self.year}년 영업이익은 {op}억 원으로, 전년 대비 "
                f"{metrics.get('영업이익 전년 대비 증감률', '').lstrip('-')}% 줄었습니다. "
                f"영업이익률은 {metrics.get('영업이익률')}%입니다. "
                "원재료 가격이 오르고 연구개발비와 해외 마케팅 비용이 늘어난 것이 원인으로 설명되어 있습니다 [C1].")
        if not retry:
            text += " 업계 평균 영업이익률은 10.2% 수준입니다."
        return Reply(text), {"role": "assistant", "content": text}


def make_llm(**kw):
    return ScriptedChat(**kw) if os.getenv("LLM_PROVIDER", "openai") == "scripted" else OpenAIChat()


def _evidence_list(ledger: Ledger, limit: int = 24) -> str:
    items = []
    for e in ledger.items()[:limit]:
        items.append(f"{e.label} {won_kr(e.value) if e.unit == '원' else f'{e.value}%'}")
    return "; ".join(items)


class Agent:
    def __init__(self, service: Service, rag=None, llm=None, max_steps: int = 6):
        self.service, self.rag, self.llm, self.max_steps = service, rag, llm, max_steps

    def _run_tool(self, name: str, args: dict, ledger: Ledger, citations: list[dict]) -> dict:
        try:
            if name == "get_key_financials":
                return self.service.financials(args["company"], int(args["year"]), args.get("report", "annual"), ledger=ledger)
            if name == "list_disclosures":
                return self.service.disclosures(args["company"], int(args.get("days", 30)))
            if name == "search_knowledge":
                return {"results": knowledge.search(args["query"])}
            if name == "search_filings":
                if self.rag is None:
                    return {"ok": False, "message": "원문 검색이 설정되지 않았습니다."}
                corp = self.service.resolve(args["company"])["corp_code"] if args.get("company") else None
                hits = self.rag.search(args["query"], corp, k=4)
                out = []
                for h in hits:
                    cid = f"C{len(citations) + 1}"
                    citations.append({"cite_id": cid, **h})
                    out.append({"cite_id": cid, "section": h["section"], "content": h["content"][:600], "url": h["url"]})
                return {"ok": True, "results": out}
            return {"ok": False, "message": f"알 수 없는 도구: {name}"}
        except AmbiguousCompany as e:
            return {"ok": False, "message": str(e), "candidates": e.candidates}
        except (DartError, KeyError, ValueError) as e:
            return {"ok": False, "message": str(e)}

    def ask(self, question: str, company: str | None = None, year: int | None = None) -> dict:
        ledger, citations, trace = Ledger(), [], []
        hint = f"\n(화면에서 선택한 회사: {company}, 기준 연도: {year})" if company else ""
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question + hint}]
        draft, attempts, result = None, 0, None
        for _ in range(self.max_steps):
            reply, raw = self.llm.chat(messages, TOOLS)
            messages.append(raw)
            if reply.tool_calls:
                for call in reply.tool_calls:
                    out = self._run_tool(call["name"], call["arguments"], ledger, citations)
                    trace.append({"tool": call["name"], "arguments": call["arguments"],
                                  "ok": out.get("ok", True) is not False})
                    messages.append({"role": "tool", "tool_call_id": call["id"],
                                     "content": json.dumps(out, ensure_ascii=False, default=str)})
                continue
            draft = reply.content or ""
            result = verify(draft, ledger)
            attempts += 1
            if result["passed"] or attempts > 1:
                break
            bad = ", ".join(u["text"] for u in result["unverified"])
            reasons = "; ".join(f"{u['text']}: {u.get('reason', '원천 값에 없음')}" for u in result["unverified"])
            trace.append({"tool": "verify_answer", "arguments": {"미검증": bad}, "ok": False})
            messages.append({"role": "user", "content":
                             f"다음 숫자는 원천 도구 결과에 없습니다: {reasons}. "
                             f"이 숫자를 빼거나 아래 원천 값 표기를 그대로 써서 답변을 다시 쓰세요.\n원천 값: {_evidence_list(ledger)}"})
        if result is None:
            return {"status": "error", "message": "답변을 만들지 못했습니다.", "trace": trace}
        trace.append({"tool": "verify_answer", "arguments": {}, "ok": result["passed"]})
        used = {c["cite_id"] for c in citations if re.search(rf"\[\s*{c['cite_id']}\s*\]", draft)}
        return {"status": "passed" if result["passed"] else "blocked",
                "answer": draft, "retried": attempts > 1, "verification": result, "trace": trace,
                "citations": [{**c, "used": c["cite_id"] in used} for c in citations],
                "model": getattr(self.llm, "name", "")}
