"""Start the MCP server and drive it as an agent would. Prints the size of each answer. No network is needed.

It works on a copy of the workspace, so nothing in the original changes.
Usage: EVIDENCEDESK_HOME=<workspace with a review> python tests/mcp_smoke.py [review_id]
"""
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
RID = int(sys.argv[1]) if len(sys.argv) > 1 else 1


async def main():
    home = Path(os.environ.get("EVIDENCEDESK_HOME") or Path.home() / ".evidencedesk")
    copy = Path(tempfile.mkdtemp(prefix="edsmoke"))
    for f in home.glob("evidencedesk.db*"):
        shutil.copy(f, copy / f.name)
    env = {**os.environ, "EVIDENCEDESK_HOME": str(copy), "PYTHONPATH": sys.path[0]}
    params = StdioServerParameters(command=sys.executable, args=["-m", "evidencedesk", "mcp"], env=env)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = (await s.list_tools()).tools
            names = [t.name for t in tools]
            assert not {"settle", "set_credential", "reviewer_decision"} & set(names)
            print(f"{len(tools)} tools, {sum(len(json.dumps(t.input_schema)) + len(t.description or '') for t in tools)} characters of descriptions")

            async def call(tool, expect=None, **kw):
                txt = (await s.call_tool(tool, kw)).content[0].text
                print(f"\n>>> {tool}({json.dumps(kw)[:90]}) {len(txt)} characters\n{txt[:400]}" + ("…" if len(txt) > 400 else ""))
                assert expect is None or re.search(expect, txt), f"{tool}: expected {expect}"
                return txt
            await call("guide", "read once")
            await call("join", name="Smoke test", doing="looking around")
            await call("status", review_id=RID)
            await call("resume", review_id=RID)
            await call("plan_search", "pubmed", review_id=RID, query='TITLE_ABSTRACT("nanopore sequencing" AND pneumonia)')
            await call("batch", review_id=RID, stage="ta", n=2, abstract_chars=200)
            await call("find", review_id=RID, query="sensitivity")
            made = await call("claim", r"^CLM-\d+ proposed", review_id=RID, text="A test claim that rests on nothing yet.", topic="Test", stage="Cost")
            await call("claim", "rests on 0 studies", review_id=RID, claim_id=made.split()[0])
            await call("op", "is for people", name="settle", args={"review_id": RID, "refs": [made.split()[0]], "decision": "approve", "reviewer": "x"})
            await call("op", "It takes: ", name="add_gap", args={"nothing": 1})
            await call("waiting", review_id=RID)
    shutil.rmtree(copy)
    print("\nall good")

asyncio.run(main())
