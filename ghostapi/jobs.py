"""Local U of T jobs experiment. Activate only verified Playwright exports."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from Agents.browser_worker.ghost_adapter import lookup_request, digest
from .api.models import LookupRequest
from .api.service import compatible
from Agents.browser_worker.policy import validate_request
from . import jobs_site
from .jobs_compiler import compile_jobs

REUSES_BEFORE_EXPORT = 2


def _folder(store, workflow):
    root = store.path.with_name(store.path.name + ".jobs")
    return root / f"v{workflow['version']}-{digest(workflow['definition'])[:16]}"


def _active(folder):
    try:
        return json.loads((folder / "active.json").read_text())
    except FileNotFoundError:
        return None


def _write(path: Path, text: str):
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        f.write(text)
    Path(f.name).replace(path)


def _activate(store, workflow, previous, source, label):
    folder = _folder(store, workflow)
    sha = sha256(source.encode()).hexdigest()
    revision = previous["revision"] + 1 if previous else 1
    state = dict(
        revision=revision,
        sha256=sha,
        submit_label=label,
        script=f"jobs-r{revision}-{sha[:12]}.py",
    )
    # Serialize competing MCP processes only during the final atomic switch.
    with store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if _active(folder) != previous:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder / state["script"], source)
        _write(folder / "active.json", json.dumps(state))
    return state


def _search(source):
    # Only compile freshly rendered code from the trusted template. The exported
    # .py is for standalone use and never imported from a writable directory.
    module = {"__name__": "ghost_jobs_export"}
    exec(compile(source, "<ghost_jobs_export>", "exec"), module)
    return module["search"]


async def _verify(source, query, reference=None):
    """Check exact ordered records, one positive term and an explicit empty."""
    search = _search(source)
    output = await search(query)
    if not output["ok"]:
        return output
    if reference is None:
        # Rediscover the current form without replaying the obsolete label,
        # recording a new candidate, or using an external registry.
        worker, raw = jobs_site.make_job(query)
        report = await worker._run(raw)
        if report.outcome != "succeeded":
            return {"ok": False, "code": "DISCOVERY_FAILED"}
        reference = [row.data for row in report.records]
    if output["records"] != reference:
        return {"ok": False, "code": "RESULT_MISMATCH"}
    positive, _, negative = jobs_site.QUALIFICATION_QUERIES
    probe = negative if reference else positive
    checked = await search(probe)
    if not checked["ok"] or bool(checked["records"]) == bool(reference):
        return {"ok": False, "code": "PROBE_FAILED"}
    return dict(output, checks=[query, probe])


def _handoff(workflow, state, query, failure):
    labels = failure["observed"]
    repairable = (
        failure["step"] == "click"
        and failure["code"] == "submit_label_mismatch"
        and len(labels) == 1
        and bool(labels[0])
        and labels[0] != failure["expected"]
    )
    return {
        "failure": failure,
        "repairable": repairable,
        "incident": digest([digest(workflow["definition"]), state, query, failure]),
        "tool": "ghost_jobs_repair" if repairable else None,
    }


def _artifact(state, folder):
    return {"revision": state["revision"], "script": str(folder / state["script"])}


async def _compiled(store, workflow, state, result, repair):

    query = result["query"]
    folder = _folder(store, workflow)
    result.update(
        mode="playwright",
        artifact=_artifact(state, folder),
        qualification={"status": "qualified"},
        metrics={"model_calls": 0},
    )
    source = compile_jobs(workflow, submit_label=state["submit_label"])
    if sha256(source.encode()).hexdigest() != state["sha256"]:
        result["failures"].append("EXPORT_CHANGED")
        return
    output = await _search(source)(query)
    if output["ok"]:
        if repair:
            result["failures"].append("STALE_INCIDENT")
        else:
            result["records"] = output["records"]
        return

    failure = output["failure"]
    handoff = _handoff(workflow, state, query, failure)
    result.update(handoff=handoff, mode="handoff")
    if not repair:
        result["failures"].append(failure["code"])
        return

    # Reproduce the incident on a new page before accepting a narrow correction.
    incident, label = repair
    if (
        not handoff["repairable"]
        or incident != handoff["incident"]
        or [label] != failure["observed"]
    ):
        result["failures"].append("REPAIR_REJECTED")
        return
    candidate = compile_jobs(workflow, submit_label=label)
    verified = await _verify(candidate, query)
    if not verified["ok"]:
        result["failures"].append(verified.get("code", "REPAIR_FAILED"))
        return
    active = _activate(store, workflow, state, candidate, label)
    if not active:
        result["failures"].append("STALE_INCIDENT")
        return
    result.pop("handoff")
    result.update(
        mode="repaired",
        artifact=_artifact(active, folder),
        checks=verified["checks"],
        records=verified["records"],
    )


async def run_jobs(flow, raw, result, store, learn, repair):
    task, site = validate_request(raw, flow.worker.sites)
    request = LookupRequest(**lookup_request(task, site, flow.agent_id))
    workflow = next(
        (
            w
            for w in store.qualified_candidates(site.site_id, task.operation)
            if compatible(request, w["definition"])
        ),
        None,
    )
    if workflow:
        result.update(skill_id=workflow["skill_id"], version=workflow["version"])
        state = _active(_folder(store, workflow))
        if state:
            await _compiled(store, workflow, state, result, repair)
            return
    if repair:
        result["failures"].append("NO_ACTIVE_SCRIPT")
        return

    await learn(flow, raw, result)
    if (
        result["failures"]
        or result["mode"] != "reuse"
        or not workflow
        or result["version"] != workflow["version"]
    ):
        return
    with store.connection() as db:
        count = db.execute(
            """SELECT count(*) FROM workflow_runs WHERE skill_id=? AND version=?
               AND kind='reuse' AND status='succeeded'""",
            (workflow["skill_id"], workflow["version"]),
        ).fetchone()[0]
    result["successful_reuses"] = count
    if count < REUSES_BEFORE_EXPORT:
        return

    # A failed optimization must never replace a valid Ghost search.
    try:
        source = compile_jobs(workflow)
        verified = await _verify(source, result["query"], result["records"])
        if not verified["ok"]:
            result["promotion"] = {
                "status": "rejected",
                "reason": verified.get("code", verified.get("failure", {}).get("code")),
            }
            return
        active = _activate(store, workflow, None, source, None)
        if active:
            result.update(
                artifact=_artifact(active, _folder(store, workflow)),
                promotion={"status": "activated", "checks": verified["checks"]},
            )
    except (ValueError, OSError):
        result["promotion"] = {"status": "rejected", "reason": "EXPORT_FAILED"}
