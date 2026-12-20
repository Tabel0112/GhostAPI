import pytest
from unittest.mock import AsyncMock
from ghostapi.live_site import make_job, SearchBrowser, START, SearchDiscovery
from Agents.browser_worker.policy import validate_request
from Agents.browser_worker.schemas import WorkerError


@pytest.mark.parametrize("query", ["", "  ", "foo  bar", "a/b", "a?x", "a\n", "x" * 65])
def test_invalid_query(query):
    with pytest.raises(ValueError):
        make_job(query)


def test_request_is_local_public_search_only():
    worker, raw = make_job("sqlite3")
    task, site = validate_request(raw, worker.sites)
    assert worker.settings.browser == "local"
    assert worker.reasoner_factory is SearchDiscovery
    assert not task.visual_fallback_available
    assert site.start_url == START and task.parameters == {"query": "sqlite3"}
    assert "navigate" not in task.allowed_actions


@pytest.mark.asyncio
async def test_wrong_query_or_other_destination_is_blocked():
    worker, raw = make_job("sqlite3")
    browser = SearchBrowser(*validate_request(raw, worker.sites), worker.settings)
    browser.page = AsyncMock()
    for url in (
        START + "?q=other",
        "https://www.python.org/jobs/",
        START + "?q=sqlite3&q=extra",
    ):
        route = AsyncMock()
        route.request.frame = browser.page.main_frame
        route.request.url = url
        route.request.method = "GET"
        route.request.resource_type = "document"
        await browser._route(route)
        route.abort.assert_awaited_once()
        route.fetch.assert_not_called()
        with pytest.raises(WorkerError):
            browser._check_blocked()
