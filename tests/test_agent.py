from grounded_finance_mcp.core import Service
from grounded_finance_mcp.dart_client import DartClient
from grounded_finance_mcp.llm import Agent, Reply, ScriptedChat
from grounded_finance_mcp.rag import FilingRAG, HashEmbedder, MemoryStore

COMPANY = {"corp_code": "00000001", "corp_name": "테스트전자"}


def make_agent(tmp_path, llm):
    client = DartClient(offline=True)
    rag = FilingRAG(client, HashEmbedder(), MemoryStore(tmp_path / "s.json"))
    rag.index_annual_report(COMPANY, 2025)
    return Agent(Service(client), rag, llm)


def test_retry_removes_made_up_number(tmp_path):
    r = make_agent(tmp_path, ScriptedChat()).ask("영업이익이 왜 줄었나요?", "테스트전자", 2025)
    assert r["status"] == "passed" and r["retried"] is True
    assert "10.2%" not in r["answer"]
    assert [t["tool"] for t in r["trace"]][:2] == ["get_key_financials", "search_filings"]
    assert any(c["used"] for c in r["citations"])


class StubbornLLM(ScriptedChat):
    """재작성 요청을 무시하고 같은 틀린 답을 내는 LLM."""
    def chat(self, messages, tools):
        if self.step >= 1:
            self.step += 1
            text = "영업이익률은 12.3%입니다."
            return Reply(text), {"role": "assistant", "content": text}
        return super().chat(messages, tools)


def test_blocked_when_still_wrong(tmp_path):
    r = make_agent(tmp_path, StubbornLLM()).ask("영업이익률은?", "테스트전자", 2025)
    assert r["status"] == "blocked"
    assert r["verification"]["unverified"][0]["text"] == "12.3%"
