"""Read-only search of the first three University of Toronto jobs."""

import re
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import Error as PlaywrightError

from Agents.browser_worker.config import SiteConfig
from Agents.browser_worker.schemas import FailureCode as C, WorkerError
from .live_site import PublicSearchBrowser, build_job

SITE_DESCRIPTION = "Return the first three public University of Toronto job titles and links in page order."
QUALIFICATION_QUERIES = ("Library", "Analyst", "Zzghostvacancy")
START = "https://jobs.utoronto.ca/search/"
FORM = 'form[method="get" i][name="keywordsearch"][action="/search/"]'
TABLE = "table#searchresults"
EMPTY = "#noresults-message"
RESULTS = TABLE + ", " + EMPTY
ROW = TABLE + " > tbody > tr.data-row:nth-child(-n+3 of .data-row)"
TITLE = ROW + " > td.colTitle > span.jobTitle.hidden-phone"

PATTERN = r"[A-Za-z0-9][A-Za-z0-9 -]{0,49}"


class SearchSite(SiteConfig):
    observation_scope: str
    observed_elements: str
    empty_message: str


SITE = SearchSite(
    site_id="jobs.utoronto.ca",
    start_url=START,
    allowed_domains=["jobs.utoronto.ca"],
    allowed_url_patterns=[START, "https://jobs.utoronto.ca/job/*"],
    allowed_query_keys=["q"],
    observation_scope="body",
    observed_elements=", ".join(
        [
            FORM + " input[name=q]",
            FORM + " :is(button,input)[type=submit]",
            TITLE,
            TITLE + " > a.jobTitle-link",
            EMPTY,
        ]
    ),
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
    output_schema_id="utoronto-jobs-top3.v1",
    record_schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "url"],
        "properties": {
            "title": {"type": "string", "minLength": 1},
            "url": {
                "type": "string",
                "format": "uri",
                "pattern": r"^https://jobs\.utoronto\.ca/job/[^?#\s]+$",
            },
        },
    },
    results_selector=RESULTS,
    record_selector=TITLE,
    max_records=3,
    empty_selector=EMPTY,
    empty_message="The 0 most recent jobs posted by University of Toronto are listed below for your convenience.",
    parameter_evidence=[
        {
            "parameter": "query",
            "selector": FORM + " input[name=q]",
            "attribute": "value",
        }
    ],
)


class SearchBrowser(PublicSearchBrowser):
    async def execute(self, decision, obs):
        if decision.action_type == "click":
            # Native GET still submits q from the actual input. Drop only known
            # default fields in the live form, never overwrite the entered term.
            await self.page.locator(FORM).evaluate(
                """(form, query) => form.addEventListener('formdata', event => {
                    const data = event.formData;
                    if (data.get('q') !== query) return;
                    for (const [key, expected] of Object.entries({
                        createNewAlert: 'false',
                        optionsFacetsDD_facility: '',
                        optionsFacetsDD_customfield5: ''
                    })) {
                        if (data.getAll(key).length === 1 && data.get(key) === expected)
                            data.delete(key);
                    }
                }, {once: true})""",
                self.task.parameters["query"],
            )
        return await super().execute(decision, obs)

    async def _snapshot(self):
        try:
            data = await super()._snapshot()
        except PlaywrightError:
            raise WorkerError(
                C.PRECONDITION_FAILED, "Search form missing or unreadable."
            ) from None
        signals = data["signals"]
        # The initial page already lists unfiltered vacancies.
        if self.page.url == START:
            signals.update(
                results_ready=False, record_refs=[], record_count=0, empty=False
            )
        elif signals["results_ready"]:
            params = parse_qs(urlsplit(self.page.url).query, keep_blank_values=True)
            if params != {"q": [self.task.parameters["query"]]}:
                raise WorkerError(
                    C.VALIDATION_FAILED, "Results URL does not match this request."
                )
            # An unrecognized first row would silently shift positions 2–4
            # into the top three. Reject the same layout drift as the export.
            rows = TABLE + " > tbody > tr"
            count = await self.page.locator(rows).count()
            if (
                await self.page.locator(rows + ":not(.data-row)").count()
                or min(self.site.max_records, count) != signals["record_count"]
                or bool(count) == bool(signals["empty"])
            ):
                raise WorkerError(
                    C.VALIDATION_FAILED, "Unrecognized or incomplete result list."
                )
        return data


def probes(query):
    first, second, negative = QUALIFICATION_QUERIES
    positives = [q for q in (first, second, "Data") if q.casefold() != query.casefold()]
    if query.casefold() == negative.casefold():
        negative = "Zzghostempty"
    return (*positives[:2], negative)


def make_job(query: str):
    if (
        not isinstance(query, str)
        or not re.fullmatch(PATTERN, query)
        or query.strip() != query
        or "  " in query
    ):
        raise ValueError(
            "Use 1-50 letters, digits, single spaces or hyphens, starting with a letter or digit."
        )
    return build_job(query, SITE, SearchBrowser, SITE_DESCRIPTION)
