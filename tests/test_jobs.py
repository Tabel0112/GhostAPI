"""Use a real browser with synthetic GET responses, isolated from the public site."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.async_api import Route

from ghostapi import jobs, jobs_site, mcp_server as server


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("GHOST_DATABASE_PATH", str(tmp_path / "jobs.sqlite3"))
    page = SimpleNamespace(button="Search", wrong_empty=False, requests=[], drift=None)
    fulfill = Route.fulfill

    async def fetch(route, **kw):
        assert kw.get("max_redirects") == 0
        return SimpleNamespace(
            status=200, headers={}, ok=True, body=AsyncMock(return_value=b"")
        )

    async def serve(route, **kw):
        url = route.request.url
        assert route.request.method == "GET"
        assert url.split("?")[0] == jobs_site.START
        term = parse_qs(urlsplit(url).query).get("q", [""])[0]
        page.requests.append(term)
        form = f"""<form name="keywordsearch" method="get" action="/search/">
          <input type="text" name="q" aria-label="Search Keywords" value="{term}">
          <input type="submit" value="{page.button}"></form>"""
        rows = f"""<table id="searchresults"><tbody><tr class="data-row">
          <td class="colTitle"><span class="jobTitle hidden-phone">
          <a class="jobTitle-link" href="/job/Toronto-Test/123/">Job {term}</a>
          </span></td></tr></tbody></table>"""
        if page.drift == "first_row":
            row = rows[rows.index("<tr ") : rows.index("</tr>") + 5]
            four = row.replace("data-row", "renamed") + "".join(
                row.replace("123", str(i)).replace("Job ", f"Job {i} ")
                for i in range(2, 5)
            )
            rows = rows.replace(row, four)
        elif page.drift == "link":
            rows = rows.replace("/job/Toronto-Test/123/", "/search/")
        elif page.drift == "button":
            form = form.replace(
                f'<input type="submit" value="{page.button}">',
                f'<button type="submit">{page.button}</button>',
            )
        empty = f'<div id="noresults-message">{jobs_site.SITE.empty_message}</div>'
        body = empty if term.startswith("Zzghost") and not page.wrong_empty else rows
        await fulfill(route, status=200, content_type="text/html", body=form + body)

    monkeypatch.setattr(Route, "fetch", fetch)
    monkeypatch.setattr(Route, "fulfill", serve)
    monkeypatch.setattr(Route, "continue_", serve)
    return page


async def test_no_repair_without_active_export(site):
    result = await server.ghost_jobs_repair("Test", "bad", "Search")
    assert result["failures"] == ["NO_ACTIVE_SCRIPT"]
    assert (await server.ghost_jobs("https://example.org"))["failures"] == [
        "INVALID_INPUT"
    ]
    assert not site.requests


@pytest.mark.browser
async def test_jobs_promotion_handoff_and_rollback(site):
    learned = await server.ghost_jobs("Data")
    assert learned["ok"] and learned["qualification"]["status"] == "qualified", learned
    first = await server.ghost_jobs("Developer")
    assert first["successful_reuses"] == 1 and "artifact" not in first
    site.wrong_empty = True
    refused = await server.ghost_jobs("Science")
    assert refused["ok"] and refused["promotion"]["status"] == "rejected", refused
    assert "artifact" not in refused
    site.wrong_empty = False
    promoted = await server.ghost_jobs("Research")
    assert promoted["promotion"]["status"] == "activated", promoted
    old = Path(promoted["artifact"]["script"])
    original = old.read_bytes()
    # No execution of local edits, no dependence on an open MCP session.
    old.write_text("raise AssertionError('edited export')")
    server._registry.cache_clear()
    fast = await server.ghost_jobs("Finance")
    assert (
        fast["mode"] == "playwright" and fast["records"][0]["title"] == "Job Finance"
    ), fast
    old.write_bytes(original)

    site.button = "Find openings"
    site.drift = "button"
    failed = await server.ghost_jobs("Manager")
    assert not failed["ok"] and failed["records"] == [] and failed["mode"] == "handoff"
    handoff = failed["handoff"]
    assert handoff["repairable"] and handoff["failure"]["observed"] == [site.button]
    incident = handoff["incident"]
    denied = await server.ghost_jobs_repair("Manager", incident, "Unobserved")
    assert denied["failures"] == ["REPAIR_REJECTED"]
    site.wrong_empty = True
    rejected = await server.ghost_jobs_repair("Manager", incident, site.button)
    assert (
        rejected["failures"] == ["PROBE_FAILED"] and rejected["records"] == []
    ), rejected
    assert jobs._active(old.parent)["revision"] == 1
    site.wrong_empty = False
    fixed = await server.ghost_jobs_repair("Manager", incident, site.button)
    assert (
        fixed["ok"]
        and fixed["mode"] == "repaired"
        and fixed["artifact"]["revision"] == 2
    ), fixed
    assert old.read_bytes() == original
    server._registry.cache_clear()
    replay = await server.ghost_jobs("Engineering")
    assert (
        replay["mode"] == "playwright"
        and replay["records"][0]["title"] == "Job Engineering"
    )
    stale = await server.ghost_jobs_repair("Manager", incident, site.button)
    assert stale["failures"] == ["STALE_INCIDENT"]


def test_ambiguous_button_has_no_repair_tool():
    handoff = jobs._handoff(
        {"definition": {}},
        {},
        "Data",
        {
            "code": "submit_label_mismatch",
            "step": "click",
            "expected": "Search",
            "observed": ["Find", "Apply"],
        },
    )
    assert not handoff["repairable"] and not handoff["tool"]


@pytest.mark.browser
async def test_reject_changed_rows_and_non_job_links_before_export(site):
    for mode in ("exploration", "reuse"):
        for drift in ("first_row", "link"):
            site.drift = drift
            result = await server.ghost_jobs("Science")
            assert result["mode"] == mode and not result["ok"], result
            assert result["records"] == [] and "artifact" not in result
            assert set(result["failures"]) & {
                "VALIDATION_FAILED",
                "EXTRACTION_FAILED",
            }, result
        if mode == "exploration":
            site.drift = None
            assert (await server.ghost_jobs("Data"))["ok"]
