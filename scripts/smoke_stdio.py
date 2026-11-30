"""MCP 프로토콜(stdio)로 서버를 띄워 도구 목록 조회와 호출을 확인하는 점검 스크립트."""
import asyncio
import os
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def main():
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    params = StdioServerParameters(command=sys.executable, args=["-m", "grounded_finance_mcp"], env=env, cwd=str(ROOT))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("도구:", [t.name for t in tools.tools])
            res = await s.call_tool("get_key_financials", {"company": "테스트전자", "year": 2025})
            print("get_key_financials:", res.content[0].text[:120].replace("\n", " "), "...")
            res = await s.call_tool("verify_answer", {"answer": "영업이익률은 8.0%, 영업이익은 3,100억 원입니다."})
            print("verify_answer:", res.content[0].text[:160].replace("\n", " "), "...")

asyncio.run(main())
