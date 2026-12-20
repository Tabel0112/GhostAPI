"""Exercise the same entry point as Codex in isolated processes."""

import os
from pathlib import Path
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

LAUNCHER = Path(__file__).resolve().parents[1] / "run_mcp.py"


async def invoke(folder, name, query):
    env = {"GHOST_DATABASE_PATH": str(folder / "test.sqlite3")}
    if path := os.getenv("WORKER_BROWSER_EXECUTABLE"):
        env["WORKER_BROWSER_EXECUTABLE"] = path
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", str(LAUNCHER)],
        cwd=folder,
        env=env,
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == {"ghost_run", "ghost_learn", "ghost_jobs", "ghost_jobs_repair"}
        reply = await session.call_tool(name, {"query": query})
        assert not reply.isError
        return reply.structuredContent


@pytest.mark.asyncio
async def test_cold_registry_returns_miss(tmp_path):
    result = await invoke(tmp_path, "ghost_run", "sqlite3")
    assert result["mode"] == "miss" and result["failures"] == ["NO_MATCH"]
    assert result["metrics"]["actions"] == 0


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.getenv("GHOST_LIVE_TEST") != "1", reason="opt-in Python.org browser test"
)
async def test_live_changed_query_in_new_process(tmp_path):
    a = await invoke(tmp_path, "ghost_learn", "asyncio")
    assert a["ok"] and a["mode"] == "exploration" and a["records"], a["failures"]
    assert a["qualification"]["status"] == "qualified"
    assert [r["record_count"] > 0 for r in a["qualification"]["runs"]] == [
        True,
        True,
        False,
    ]
    b = await invoke(tmp_path, "ghost_run", "sqlite3")
    assert b["ok"] and b["mode"] == "reuse", b["failures"]
    assert (b["skill_id"], b["version"]) == (a["skill_id"], a["version"])
    assert b["metrics"]["model_calls"] == 0 and b["metrics"]["actions"] > 0
    assert b["records"] and b["records"] != a["records"]
