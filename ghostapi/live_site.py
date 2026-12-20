"""Read-only Python.org search. Discover permitted controls and result links on the live page."""

import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import Error as PlaywrightError

from Agents.browser_worker.browser.adapter import BrowserAdapter
from Agents.browser_worker.config import Settings, SiteConfig
from Agents.browser_worker.runner import Worker
from Agents.browser_worker.schemas import (
    Action,
    Decision,
    FailureCode as C,
    FieldSource,
    RecordMapping,
    WorkerError,
    uid,
)

SITE_DESCRIPTION = (
    "Search the first page of public Python.org site results (titles and links)."
)
QUALIFICATION_QUERIES = ("pathlib", "dataclasses", "pygzqnotarealpackage")
START = "https://www.python.org/search/"
FORM = 'form[method="get" i][action="."]'
RESULTS = FORM + " > ul.list-recent-events"
PATTERN = r"[A-Za-z0-9][A-Za-z0-9 -]{0,63}"


class SearchSite(SiteConfig):
    observation_scope: str
    empty_message: str


SITE = SearchSite(
    site_id="python.org",
    start_url=START,
    allowed_domains=["www.python.org"],
    allowed_url_patterns=["https://www.python.org/*"],
    allowed_query_keys=["q"],
    observation_scope=FORM,
    controls=[
        {
            "selector": FORM + " input[name=q][type=text]",
            "actions": ["fill"],
            "parameter": "query",
        },
        {"selector": FORM + " :is(button,input)[type=submit]", "actions": ["click"]},
    ],
    parameters_schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["query"],
        "properties": {"query": {"type": "string", "pattern": "^" + PATTERN + "$"}},
    },
    output_schema_id="python-search.v1",
    record_schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "url"],
        "properties": {
            "title": {"type": "string", "minLength": 1},
            "url": {"type": "string", "format": "uri"},
        },
    },
    results_selector=RESULTS,
    record_selector=RESULTS + " > li > h3",
    empty_selector=RESULTS + " > li:only-child:not(:has(h3))",
    empty_message="No results found.",
    parameter_evidence=[
        {
            "parameter": "query",
            "selector": FORM + " input[name=q]",
            "attribute": "value",
        }
    ],
)


class PublicSearchBrowser(BrowserAdapter):
    async def _route(self, route):
        # Only the search HTML is required. No scripts, links, assets or other hosts.
        req = route.request
        if req.resource_type != "document" or req.frame != self.page.main_frame:
            await route.abort()
            return
        parts = urlsplit(req.url)
        if (
            req.method != "GET"
            or req.url.split("?")[0] != self.site.start_url
            or (
                parts.query
                and parse_qs(parts.query, keep_blank_values=True)
                != {"q": [self.task.parameters["query"]]}
            )
        ):
            self.blocked = WorkerError(
                C.DOMAIN_NOT_ALLOWED, "Unexpected search destination."
            )
            await route.abort()
            return
        await super()._route(route)

    async def settle(self, decision, before):
        if decision.action_type != "click":
            return await super().settle(decision, before)
        # Form submission replaces the document. Reading the old controls during
        # the navigation can race the destruction of their execution context.
        try:
            await self.page.wait_for_url(
                lambda url: url.startswith(self.site.start_url + "?")
                and parse_qs(urlsplit(url).query, keep_blank_values=True)
                == {"q": [self.task.parameters["query"]]},
                wait_until="domcontentloaded",
                timeout=8000,
            )
            await self.page.locator(self.site.results_selector).wait_for(state="visible", timeout=1500)
        except PlaywrightError:
            self._check_blocked()
            raise WorkerError(
                C.PRECONDITION_FAILED, "Expected search page did not load."
            ) from None


class SearchBrowser(PublicSearchBrowser):
    async def _snapshot(self):
        try:
            data = await super()._snapshot()
        except PlaywrightError:
            raise WorkerError(
                C.PRECONDITION_FAILED, "Search form missing or unreadable."
            ) from None
        signals = data["signals"]
        if signals["results_ready"]:
            params = parse_qs(urlsplit(self.page.url).query, keep_blank_values=True)
            if params != {"q": [self.task.parameters["query"]]}:
                raise WorkerError(
                    C.VALIDATION_FAILED, "Results URL does not match this request."
                )
            rows = await self.page.locator(RESULTS + " > li").count()
            if rows != signals["record_count"] + int(signals["empty"]):
                raise WorkerError(
                    C.VALIDATION_FAILED, "Unrecognized or incomplete result list."
                )
        return data


def unique(items):
    found = list(items)
    if len(found) != 1:
        raise WorkerError(
            C.TARGET_AMBIGUOUS if found else C.TARGET_NOT_FOUND,
            "Expected a single unambiguous search element.",
        )
    return found[0]


class SearchDiscovery:
    """Bounded DOM policy. Derive identities and field mappings, never execute page text."""

    model_id = "search-dom-discovery.v1"
    uses_model = False

    def __init__(self, settings):
        self.extracted = False

    async def decide(self, context):
        obs = context["observation"]
        params = context["task"]["parameters"]
        elements = obs["elements"]
        signals = obs["signals"]

        def choose(kind, target=None, change="unchanged", records=None, key=None):
            return Decision(
                action_type=kind,
                arguments=Action(
                    observation_id=obs["observation_id"],
                    target_ref=target["ref"] if target else None,
                    semantic_target=target["name"] if target else "",
                    expected_change=change,
                    value=params[key] if key else None,
                    value_origin={"kind": "parameter", "key": key} if key else None,
                    reason="Resolve from current form state.",
                    records=records or [],
                    failure_code=None,
                    visual_question=None,
                    url=None,
                ),
            )

        if self.extracted:
            return choose("report_success")
        if not signals["results_ready"]:
            for key, value in params.items():
                field = unique(
                    e
                    for e in elements
                    if "fill" in e["permitted_actions"]
                    and e["attributes"].get("bound_parameter") == key
                )
                if field["value"] != value:
                    return choose("fill", field, "value_equals", key=key)
            submit = unique(
                e
                for e in elements
                if "click" in e["permitted_actions"] and e["role"] == "button"
            )
            return choose("click", submit, "results_ready")
        rows = []
        for ref in signals["record_refs"]:
            link = unique(
                e
                for e in elements
                if e["parent_ref"] == ref and e["role"] == "link" and e["href"]
            )
            rows.append(
                RecordMapping(
                    container_ref=ref,
                    fields=[
                        FieldSource(
                            field="title", element_ref=link["ref"], attribute="text"
                        ),
                        FieldSource(
                            field="url", element_ref=link["ref"], attribute="href"
                        ),
                    ],
                )
            )
        self.extracted = True
        return choose("extract_records", records=rows)


def make_job(query: str):
    if (
        not isinstance(query, str)
        or not re.fullmatch(PATTERN, query)
        or query.strip() != query
        or "  " in query
    ):
        raise ValueError(
            "Use 1-64 letters, digits, single spaces or hyphens, starting with a letter or digit."
        )
    return build_job(query, SITE, SearchBrowser, SITE_DESCRIPTION)


def build_job(query, site, browser, description):
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    executable = os.getenv("WORKER_BROWSER_EXECUTABLE") or (
        chrome if Path(chrome).is_file() else None
    )
    worker = Worker(
        sites={site.site_id: site},
        settings=Settings(browser="local", browser_executable=executable),
        browser_factory=browser,
        reasoner_factory=SearchDiscovery,
    )
    return worker, {
        "schema_version": "0.2",
        "request_id": uid(),
        "run_id": uid(),
        "subtask_id": "search",
        "objective": description,
        "site_id": site.site_id,
        "operation": "search_extract",
        "start_url": site.start_url,
        "session": {"ownership": "worker"},
        "parameters": {"query": query},
        "output_schema_id": site.output_schema_id,
        "success_conditions": [],
        "allowed_actions": ["fill", "click", "extract_records", "report_success"],
        "allowed_domains": site.allowed_domains,
        "allowed_url_patterns": site.allowed_url_patterns,
        "required_evidence": ["observations", "action_trace", "field_sources"],
        "budgets": {"max_actions": 5, "max_runtime_seconds": 30},
        "visual_fallback_available": False,
    }
