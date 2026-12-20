"""Offline checks of both the compiler and its generated standalone script."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from playwright.async_api import Route

from ghostapi.jobs_compiler import compile_jobs

START = "https://jobs.utoronto.ca/search/"


@pytest.fixture
def workflow():
    def control(action, role, label, value, change):
        return {
            "action": action,
            "target": {"strategy": "semantic", "role": role, "label": label},
            "value": value,
            "expected_state": {"change": change},
        }

    fields = [
        {
            "field": name,
            "attribute": attr,
            "target": {"tag": "a", "role": "link", "attributes": {}},
        }
        for name, attr in (("title", "text"), ("url", "href"))
    ]
    return {
        "status": "qualified",
        "skill_id": "jobs.utoronto.ca.search_extract",
        "version": 1,
        "definition": {
            "schema_version": "0.2",
            "site_id": "jobs.utoronto.ca",
            "operation": "search_extract",
            "output_schema_id": "utoronto-jobs-top3.v1",
            "preconditions": ["start_url=" + START],
            "input_schema": {
                "query": {
                    "type": "string",
                    "required": True,
                    "minimum": None,
                    "maximum": None,
                }
            },
            "parameters": {"query": "original-term"},
            "required_outputs": ["title", "url"],
            "allowed_actions": ["click", "extract", "fill"],
            "steps": [
                control(
                    "fill",
                    "textbox",
                    "Keywords",
                    {"parameter": "query"},
                    "value_equals",
                ),
                control("click", "button", "Find", None, "results_ready"),
                {
                    "action": "extract",
                    "target": None,
                    "value": None,
                    "expected_state": {"change": "unchanged", "fields": fields},
                },
            ],
            "source": {"artifacts": {"private-artifact": "private-value"}},
        },
    }


def exported(workflow, label=None):
    source = compile_jobs(workflow, submit_label=label)
    assert not any(
        s in source for s in ("ghostapi", "Agents.", "original-term", "private-value")
    )
    module = {"__name__": "exported"}
    exec(compile(source, "exported.py", "exec"), module)
    return module


@pytest.mark.parametrize(
    "path,value",
    [
        (["status"], "candidate"),
        (["definition", "site_id"], "other.example"),
        (["definition", "output_schema_id"], "other"),
        (["definition", "allowed_actions"], ["fill", "click", "extract", "navigate"]),
        (["definition", "steps", 0, "value"], "fixed query"),
        (["definition", "steps", 1, "action"], "navigate"),
        (["definition", "steps", 1, "target", "strategy"], "path"),
        (
            ["definition", "steps", 2, "expected_state", "fields", 0, "attribute"],
            "innerHTML",
        ),
    ],
)
def test_reject_unsupported_workflows(workflow, path, value):
    node = workflow
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValueError):
        compile_jobs(workflow)


def test_recipe_strings_are_inert(workflow):
    label = '"]; raise RuntimeError("unexpected") #'
    module = exported(workflow, label)
    assert module["SUBMIT"] == label
    assert exported(workflow, "🔎 Search")["SUBMIT"] == "🔎 Search"
    assert module["KEYWORD"] == "Keywords"
    for invalid in ("", "x\ny", "x" * 81, 3):
        with pytest.raises(ValueError):
            compile_jobs(workflow, submit_label=invalid)
    assert (asyncio.run(module["search"]("bad&query")))["failure"][
        "code"
    ] == "invalid_query"


FORM = """
<style id="antiClickjack">body{display:none !important;}</style>
<form name="keywordsearch" action="/search/" method="get">
<input name="createNewAlert" value="false" type="hidden">
<input name="q" aria-label="Keywords" type="text" value="Data Science">
<input type="submit" value="Find">
</form>
<script>document.querySelector('form').remove()</script>
<img src="https://other.example/tracker">
"""
TABLE = (
    '<table id="searchresults"><tbody>'
    + "".join(
        f'<tr class="data-row"><td class="colTitle"><span class="jobTitle hidden-phone">'
        f'<a class="jobTitle-link" href="/job/{i}/">Job {i}</a></span>'
        '<a class="jobTitle-link" href="/job/duplicate/">Phone duplicate</a></td></tr>'
        for i in range(4)
    )
    + "</tbody></table>"
)
EMPTY = '<p id="noresults-message">The 0 most recent jobs posted by University of Toronto are listed below for your convenience.</p>'
EXPECTED = [
    {"title": f"Job {i}", "url": f"https://jobs.utoronto.ca/job/{i}/"} for i in range(3)
]


@pytest.fixture
def pages(monkeypatch):
    calls = []
    page = SimpleNamespace(
        first=FORM.replace("Data Science", ""),
        result=FORM + TABLE,
        status=200,
        calls=calls,
    )

    async def fetch(route, **kwargs):
        request = route.request
        calls.append((request.method, request.url, kwargs["max_redirects"]))
        body = page.first if request.url == START else page.result
        return SimpleNamespace(
            status=page.status, body=AsyncMock(return_value=body.encode())
        )

    monkeypatch.setattr(Route, "fetch", fetch)
    return page


@pytest.mark.browser
def test_exact_repair_and_native_get(workflow, pages):
    pages.first = pages.first.replace('value="Find"', 'value="Find vacancies"')
    result = asyncio.run(exported(workflow)["search"]("Data Science"))
    assert result == {
        "ok": False,
        "records": [],
        "failure": {
            "step": "click",
            "code": "submit_label_mismatch",
            "url": START,
            "expected": "Find",
            "observed": ["Find vacancies"],
        },
    }
    assert pages.calls == [("GET", START, 0)]
    pages.calls.clear()
    repaired = exported(workflow, result["failure"]["observed"][0])
    assert asyncio.run(repaired["search"]("Data Science")) == {
        "ok": True,
        "records": EXPECTED,
    }
    assert pages.calls == [("GET", START, 0), ("GET", START + "?q=Data+Science", 0)]


@pytest.mark.browser
def test_no_redirects(workflow, pages):
    pages.status = 302
    result = asyncio.run(exported(workflow)["search"]("Data Science"))
    assert not result["ok"] and result["failure"]["step"] == "open"
    assert pages.calls == [("GET", START, 0)]


@pytest.mark.browser
@pytest.mark.parametrize(
    "html,code",
    [
        (FORM + EMPTY, None),
        (FORM, "results_mismatch"),
        (FORM + TABLE + EMPTY, "results_mismatch"),
        (FORM.replace("Data Science", "wrong") + TABLE, "query_mismatch"),
        (FORM + TABLE.replace("Job 1", ""), "link_mismatch"),
        (FORM + TABLE.replace("data-row", "unknown", 1), "row_mismatch"),
        (
            FORM + TABLE.replace("/job/2/", "https://other.example/job/2/"),
            "invalid_job",
        ),
    ],
)
def test_failed_extraction_never_returns_partial_records(workflow, pages, html, code):
    pages.result = html
    result = asyncio.run(exported(workflow)["search"]("Data Science"))
    assert result["records"] == []
    if code:
        assert not result["ok"] and result["failure"]["code"] == code
    else:
        assert result["ok"]
