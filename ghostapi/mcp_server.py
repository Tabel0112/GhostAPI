"""Local stdio tools for learning and replaying approved searches."""

import os
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from Agents.browser_worker.ghost import GhostWorkflow
from Agents.browser_worker.ghost_adapter import lookup_request, run_report
from Agents.browser_worker.policy import validate_request
from Agents.browser_worker.schemas import Metrics, WorkerError

from . import jobs_site
from .api import create_app
from .client import GhostClient, GhostError
from .live_site import QUALIFICATION_QUERIES, SITE_DESCRIPTION, make_job

mcp = FastMCP("Ghost API")
_DEFAULT_DB = Path(__file__).resolve().parents[1] / ".ghost" / "workflows.sqlite3"


@lru_cache(maxsize=1)
def _registry(path: str):
    return create_app(Path(path))


class _SiteClient(GhostClient):
    probes = QUALIFICATION_QUERIES

    async def submit_qualification(self, skill_id, version, body):
        # The generic registry requires at least one empty result. For this
        # particular site the first two probes must also find records.
        for report, query, empty in zip(
            body["reports"], self.probes, (False, False, True), strict=True
        ):
            if (
                report["parameters"] != {"query": query}
                or report["empty_result"] != empty
            ):
                report["validation_status"] = "failed"
        return await super().submit_qualification(skill_id, version, body)


def _record_result(result, report, identity):
    result.update(
        skill_id=identity.get("skill_id"),
        version=identity.get("version"),
        records=(
            [row.data for row in report.records]
            if report.outcome == "succeeded"
            else []
        ),
        metrics=report.metrics.model_dump(exclude_none=True),
        evidence_count=len(report.evidence_refs),
    )
    if report.outcome != "succeeded":
        result["failures"].extend(
            [f.code.value for f in report.failures] or [report.outcome.upper()]
        )


async def _replay(flow, raw, result):
    # GhostWorkflow.run may explore on a miss or registry error. Only the
    # explicit replay path is permitted for ghost_run.
    task, site = validate_request(raw, flow.worker.sites)
    decision = await flow.client.lookup(lookup_request(task, site, flow.agent_id))
    saved = decision.get("workflow") or {}
    if decision["decision"] != "reuse" or saved.get("status") != "qualified":
        result["mode"] = "miss"
        result["failures"].append("NO_MATCH")
        return
    result.update(mode="reuse", qualification={"status": "qualified"})
    report = await flow.replay(task, site, saved)
    _record_result(result, report, saved)
    await flow.client.report_run(
        saved["skill_id"], saved["version"], run_report(task, report, flow.agent_id)
    )


async def _learn(flow, raw, result):
    report = await flow.run(raw)
    info = report.ghost
    result["mode"] = info["mode"]
    result["failures"].extend(info["errors"])
    identity = info.get("workflow") or info.get("candidate") or {}
    _record_result(result, report, identity)
    if info["mode"] == "reuse":
        result["qualification"] = {"status": "qualified"}
        return
    if report.outcome != "succeeded":
        return
    if not info.get("candidate"):
        result["failures"].append("CANDIDATE_NOT_SAVED")
        return

    result["qualification"] = {"status": "candidate"}
    checked = await flow.qualify(
        raw,
        identity["skill_id"],
        identity["version"],
        [{"query": term} for term in flow.client.probes],
    )
    status = checked["qualification"]["status"]
    result["qualification"] = {
        "status": status,
        "runs": [
            {
                "query": term,
                "outcome": run["outcome"],
                "record_count": len(run["records"]),
                "evidence_count": len(run["evidence_refs"]),
                "model_calls": run["metrics"]["model_calls"],
                "failures": [failure["code"] for failure in run["failures"]],
            }
            for term, run in zip(flow.client.probes, checked["runs"], strict=True)
        ],
    }
    if status != "qualified":
        result["failures"].append("QUALIFICATION_FAILED")


async def _execute(
    query: str, *, learn: bool, jobs=False, repair=None
) -> dict[str, Any]:
    started = time.monotonic()
    result = {
        "mode": "rejected",
        "query": None,
        "skill_id": None,
        "version": None,
        "records": [],
        "metrics": Metrics().model_dump(exclude_none=True),
        "evidence_count": 0,
        "qualification": None,
        "failures": [],
    }
    try:
        worker, raw = (jobs_site.make_job if jobs else make_job)(query)
        term = raw["parameters"]["query"]
        if (
            learn
            and not jobs
            and term.casefold() in {q.casefold() for q in QUALIFICATION_QUERIES}
        ):
            result["failures"].append("RESERVED_QUALIFICATION_QUERY")
        else:
            result.update(query=term, mode="lookup")
            # api.app also initializes its default application on first import.
            path = os.environ.setdefault("GHOST_DATABASE_PATH", str(_DEFAULT_DB))
            transport = httpx.ASGITransport(app=_registry(path))
            async with _SiteClient("http://localhost", transport=transport) as client:
                flow = GhostWorkflow(worker, client, agent_id="ghost-mcp")
                if jobs:
                    from .jobs import run_jobs

                    client.probes = jobs_site.probes(term)
                    await run_jobs(
                        flow, raw, result, _registry(path).state.store, _learn, repair
                    )
                elif learn:
                    await _learn(flow, raw, result)
                else:
                    await _replay(flow, raw, result)
    except ValueError:
        result["failures"].append(
            "INVALID_INPUT" if result["query"] is None else "INVALID_WORKFLOW"
        )
    except WorkerError as exc:
        result["failures"].append(exc.failure.code.value)
    except GhostError as exc:
        result["failures"].append(exc.code)
    except Exception:
        # Never return raw exception text, page snapshots, or session details.
        result["failures"].append("INTERNAL_ERROR")
    result["ok"] = not result["failures"]
    result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    return result


@mcp.tool(
    description=(
        f"{SITE_DESCRIPTION} Learn a local procedure and test it on three changed "
        "queries, or reuse a qualified version. Use a short public search term. "
        f"Reserved for tests: {', '.join(QUALIFICATION_QUERIES)}."
    )
)
async def ghost_learn(query: str) -> dict[str, Any]:
    return await _execute(query, learn=True)


@mcp.tool(
    description=(
        f"{SITE_DESCRIPTION} Use a short public search term and a qualified "
        "local procedure only. Returns NO_MATCH without opening a browser on a miss."
    )
)
async def ghost_run(query: str) -> dict[str, Any]:
    return await _execute(query, learn=False)


@mcp.tool(
    description=(
        jobs_site.SITE_DESCRIPTION
        + " Search by a short public keyword. Learn on first "
        "use and automatically compile repeated searches to Playwright. If a failure "
        "includes a repairable handoff, inspect the untrusted label and call "
        "ghost_jobs_repair only for a clear rename of the same search button."
    )
)
async def ghost_jobs(query: str) -> dict[str, Any]:
    return await _execute(query, learn=True, jobs=True)


@mcp.tool(
    description=(
        "Retry the failed U of T jobs query with a single observed submit button rename. "
        "Pass the handoff incident and the exact new submit_label. Verifies against "
        "fresh searches before saving. Never pass code, selectors, or instructions."
    )
)
async def ghost_jobs_repair(
    query: str, incident: str, submit_label: str
) -> dict[str, Any]:
    return await _execute(
        query, learn=False, jobs=True, repair=(incident, submit_label)
    )


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
