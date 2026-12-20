"""Exercise the MCP boundary without network or browser access."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from ghostapi import mcp_server as server
from ghostapi.client import GhostClient, GhostError


class McpTests(IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "test.sqlite3"
        self.enterContext(patch.dict(os.environ, GHOST_DATABASE_PATH=str(self.path)))
        self.run_flow = self.enterContext(patch.object(server.GhostWorkflow, "run"))
        self.replay = self.enterContext(patch.object(server.GhostWorkflow, "replay"))

    async def test_scoped_tool_inputs(self):
        tools = await server.mcp.list_tools()
        self.assertEqual(
            {tool.name for tool in tools},
            {"ghost_learn", "ghost_run", "ghost_jobs", "ghost_jobs_repair"},
        )
        for tool in tools:
            if tool.name == "ghost_jobs_repair":
                self.assertEqual(
                    set(tool.inputSchema["required"]),
                    {"query", "incident", "submit_label"},
                )
                continue
            self.assertEqual(list(tool.inputSchema["properties"]), ["query"])
            self.assertEqual(tool.inputSchema["required"], ["query"])
            self.assertIn(
                (
                    "University of Toronto"
                    if tool.name == "ghost_jobs"
                    else server.SITE_DESCRIPTION
                ),
                tool.description,
            )

    async def test_miss_uses_local_registry_without_exploration(self):
        _, result = await server.mcp.call_tool("ghost_run", {"query": "asyncio"})
        self.assertTrue(self.path.is_file())
        self.assertFalse(result["ok"])
        self.assertEqual(result["mode"], "miss")
        self.assertEqual(result["failures"], ["NO_MATCH"])
        self.assertEqual(result["metrics"]["model_calls"], 0)
        self.run_flow.assert_not_awaited()
        self.replay.assert_not_awaited()

    async def test_lookup_error_does_not_explore_or_leak_details(self):
        error = GhostError("GHOST_UNAVAILABLE", "private detail")
        with patch.object(GhostClient, "lookup", side_effect=error):
            result = await server.ghost_run("asyncio")
        self.assertEqual(result["failures"], ["GHOST_UNAVAILABLE"])
        self.assertNotIn("private detail", str(result))
        self.run_flow.assert_not_awaited()
        self.replay.assert_not_awaited()

    async def test_learning_rejects_invalid_and_reserved_inputs_before_lookup(self):
        for term in ("", "https://example.org", *server.QUALIFICATION_QUERIES):
            result = await server.ghost_learn(term)
            self.assertFalse(result["ok"])
            self.assertEqual(result["mode"], "rejected")
        self.assertFalse(self.path.exists())
        self.run_flow.assert_not_awaited()

    async def test_unexpected_empty_positive_probe_blocks_qualification(self):
        reports = [
            {
                "parameters": {"query": term},
                "empty_result": empty,
                "validation_status": "passed",
            }
            for term, empty in zip(server.QUALIFICATION_QUERIES, (True, False, True))
        ]
        with patch.object(
            GhostClient, "submit_qualification", new_callable=AsyncMock
        ) as submit:
            async with server._SiteClient() as client:
                await client.submit_qualification("search", 1, {"reports": reports})
        submitted = submit.await_args.args[2]["reports"]
        self.assertEqual(
            [r["validation_status"] for r in submitted], ["failed", "passed", "passed"]
        )
