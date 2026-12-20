"""Search public University of Toronto job listings with Playwright and Chrome."""

import argparse
import asyncio
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode

from playwright.async_api import Error as PlaywrightError, async_playwright

KEYWORD: str
SUBMIT: str
FIELDS: dict
# INSERT RECIPE

START = "https://jobs.utoronto.ca/search/"
FORM = 'form[name=keywordsearch][method="get" i][action="/search/"]'
EMPTY = "The 0 most recent jobs posted by University of Toronto are listed below for your convenience."


def _failure(step, url, code, expected, observed=()):
    return {
        "ok": False,
        "records": [],
        "failure": dict(
            step=step,
            url=url,
            code=code,
            expected=expected,
            observed=[s[:80] for s in observed[:4]],
        ),
    }


async def _extract(page):
    rows = page.locator("table#searchresults > tbody > tr.data-row")
    if await page.locator("table#searchresults > tbody > tr:not(.data-row)").count():
        return _failure("extract", page.url, "row_mismatch", "recognized job rows")
    count = await rows.count()
    banner = page.locator("#noresults-message:visible")
    if await banner.count() or not count:
        if (
            not count
            and await banner.count() == 1
            and " ".join((await banner.inner_text()).split()) == EMPTY
        ):
            return {"ok": True, "records": []}
        return _failure(
            "extract", page.url, "results_mismatch", "jobs or verified empty message"
        )

    records = []
    for i in range(min(count, 3)):
        link = rows.nth(i).locator(
            "td.colTitle > span.jobTitle.hidden-phone > a.jobTitle-link:visible"
        )
        if await link.count() != 1:
            return _failure(
                "extract",
                page.url,
                "link_mismatch",
                f"one visible job link in row {i+1}",
            )
        title = " ".join((await link.inner_text()).split())
        href = await link.evaluate("a => a.href")
        if not title or not re.fullmatch(
            r"https://jobs\.utoronto\.ca/job/[^?#\s]+", href
        ):
            return _failure(
                "extract", page.url, "invalid_job", f"title and U of T URL in row {i+1}"
            )
        values = {"text": title, "href": href}
        records.append({name: values[key] for name, key in FIELDS.items()})
    return {"ok": True, "records": records}


async def _search(browser, query):
    page = await browser.new_page(service_workers="block")
    page.set_default_timeout(10000)
    result_url = START + "?" + urlencode({"q": query})
    pending = [START, result_url]
    step, url = "open", START

    async def search_only(route):
        request = route.request
        if (
            request.resource_type != "document"
            or request.method != "GET"
            or not pending
            or request.url != pending[0]
            or request.frame != page.main_frame
        ):
            return await route.abort()
        pending.pop(0)
        # Do not let the browser follow redirects or execute site scripts.
        try:
            response = await route.fetch(max_redirects=0, timeout=9000)
            if response.status != 200:
                return await route.abort()
            body = await response.body()
        except PlaywrightError:
            return await route.abort()
        await route.fulfill(
            status=200,
            body=body,
            headers={
                "content-type": "text/html; charset=utf-8",
                "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'",
            },
        )

    async def show_top_page():
        # Site scripts are blocked. Mirror the site's own top-level-only visibility check.
        await page.evaluate(
            """() => {
            if (self === top) document.querySelector('style#antiClickjack')?.remove();
        }"""
        )

    await page.context.route("**/*", search_only)
    try:
        await page.goto(START, wait_until="domcontentloaded")
        await show_top_page()
        step = "fill"
        form = page.locator(FORM)
        box = form.locator("input[type=text][name=q]:visible")
        if await form.count() != 1 or await box.count() != 1:
            return _failure(step, url, "form_mismatch", "one keyword search form")
        if not await box.and_(
            form.get_by_role("textbox", name=KEYWORD, exact=True)
        ).count():
            return _failure(step, url, "keyword_label_mismatch", KEYWORD)
        await box.fill(query)
        if await box.input_value() != query:
            return _failure(step, url, "fill_mismatch", "requested keyword")

        step = "click"
        buttons = form.locator(":is(input,button)[type=submit]:visible")
        button = buttons.and_(form.get_by_role("button", name=SUBMIT, exact=True))
        if await buttons.count() != 1 or await button.count() != 1:
            names = await buttons.evaluate_all(
                """els => els.slice(0,4).map(el =>
                (el.getAttribute('aria-label') || el.innerText || el.value || '').trim().slice(0,81))"""
            )
            if any(
                not name
                or len(name) > 80
                or not name.isprintable()
                or " ".join(name.split()) != name
                for name in names
            ):
                return _failure(step, url, "invalid_submit_label", SUBMIT)
            return _failure(step, url, "submit_label_mismatch", SUBMIT, names)
        # Remove only the site's known defaults. The typed keyword comes from the form.
        await form.evaluate(
            """form => form.addEventListener('formdata', event => {
            const data = event.formData;
            for (const [key, value] of Object.entries({
                createNewAlert: 'false', optionsFacetsDD_facility: '', optionsFacetsDD_customfield5: ''
            })) {
                if (data.getAll(key).length === 1 && data.get(key) === value) data.delete(key);
            }
        }, {once: true})"""
        )
        await button.click()
        await page.wait_for_url(result_url, wait_until="domcontentloaded")
        await show_top_page()
        step, url = "verify", result_url
        if (
            pending
            or page.url != result_url
            or await box.count() != 1
            or await box.input_value() != query
        ):
            return _failure(
                step, url, "query_mismatch", "requested keyword on results page"
            )
        step = "extract"
        return await _extract(page)
    except PlaywrightError:
        return _failure(step, url, "browser_error", "valid U of T search page")


async def search(query: str) -> dict:
    if (
        not isinstance(query, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,49}", query)
        or query.endswith(" ")
        or "  " in query
    ):
        return _failure(
            "input",
            START,
            "invalid_query",
            "1–50 letters, digits, hyphens or single spaces",
        )
    default = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    chrome = os.getenv("WORKER_BROWSER_EXECUTABLE") or (
        default if Path(default).is_file() else None
    )
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                executable_path=chrome,
                headless=True,
            )
            try:
                return await _search(browser, query)
            finally:
                await browser.close()
    except PlaywrightError:
        return _failure("open", START, "browser_error", "local Chrome")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    print(json.dumps(asyncio.run(search(parser.parse_args().query))))
