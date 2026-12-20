# Ghost API

**Teach a browser search once, verify it on new inputs, then run it again with fresh data.**

Ghost API is a local [Model Context Protocol (MCP) server](ghostapi/mcp_server.py)
for Codex. It remembers how to search a site. Each call opens a fresh browser
and reads the current results. On the University of Toronto jobs site, Ghost can
turn a repeated search into a standalone Playwright script.

[Quick start](#quick-start) · [Try a job search](#try-a-job-search) · [Repair a workflow](#repair-a-workflow) · [Local demo](docs/catalog.md) · [MIT license](LICENSE)

## Try a job search

After [setup](#quick-start), ask Codex in a new session

> Use ghost_jobs to search for Data, Developer, Research and Engineering in that order. For each search, show the mode, the job titles and the links.

With an empty registry and a compatible [U of T jobs page](https://jobs.utoronto.ca/search/),
the four calls exercise the full workflow.

| Search | Mode | What Ghost does |
| --- | --- | --- |
| Data | `exploration` | Find the form, fill it, submit it and read the first three jobs. Save the steps and check them in three fresh sessions with different terms. |
| Developer | `reuse` | Resolve the saved controls on the current page and substitute the new keyword. |
| Research | `reuse` | After two successful replays, generate a script. Compare its titles, links and order with Ghost and check an empty result before activation. |
| Engineering | `playwright` | Run the verified script directly and return fresh results. |

The two-replay threshold is experimental. Qualification runs do not count.
If script validation fails, the successful Ghost result is still available.
There is no established speed or token saving.

## Quick start

Use Python 3.11+, a local browser and the Codex CLI. Run these commands
in a macOS or Linux shell.

```sh
git clone https://github.com/Tabel0112/GhostAPI.git
cd GhostAPI
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-mcp.txt
python -m playwright install chromium
codex mcp add ghost -- "$PWD/.venv/bin/python" -I "$PWD/run_mcp.py"
codex mcp get ghost
```

The [launcher](run_mcp.py) uses standard input and output. It starts an
in-process registry with no network listener. The four MCP tools run locally
without a Steel account or a model API key. Codex usage is separate.
For a demo that only visits a local website, see the [sample catalog](docs/catalog.md).

### Available tools

| Tool | Scope |
| --- | --- |
| `ghost_jobs(query)` | Search U of T for up to three job titles and links in page order. Learn, replay and export automatically. |
| `ghost_jobs_repair(query, incident, submit_label)` | Verify a proposed rename of the job search button and retry the failed query. |
| `ghost_learn(query)` | Learn a public [Python.org search](https://www.python.org/search/) or reuse a qualified version. Try `asyncio`. |
| `ghost_run(query)` | Replay a qualified Python.org search. Try `sqlite3`. A miss returns `NO_MATCH` without opening Chrome. |

Use a public term with results for the first call. Queries start with a letter
or digit and accept ASCII letters, digits, single spaces and hyphens. The limit
is 50 characters for jobs and 64 for Python.org. Learning checks two positive
searches and one explicit empty result. Python.org reserves `pathlib`,
`dataclasses` and `pygzqnotarealpackage` for these checks during learning.

Check `ok` before using `records`. A valid empty result has `ok=true` and
`records=[]`. A failure has `ok=false` and a `failures` list.

### Run the exported script

When `promotion.status` is `activated`, inspect the file at `artifact.script`.
Run it with the same Python environment and browser installation.

```sh
python -I /path/to/exported-script.py "Software"
```

The script prints JSON and can run without Ghost, Codex or the registry.
The [compiler](ghostapi/jobs_compiler.py) validates the recorded steps and
embeds their control labels and field mappings in a [Playwright template](ghostapi/jobs_template.py).
MCP regenerates the verified source in memory and checks its digest. Editing an
exported file does not change MCP behavior. If the template changes, a digest
mismatch returns `EXPORT_CHANGED`. Use a fresh registry to requalify.

## Repair a workflow

If the compiled search fails, Ghost returns no records and gives the caller
the failing step and URL. A simulated button rename produced this
`handoff.failure` object.

```json
{
  "step": "click",
  "url": "https://jobs.utoronto.ca/search/",
  "code": "submit_label_mismatch",
  "expected": "Search",
  "observed": ["Find current openings"]
}
```

For a clear rename of the single submit button, Codex can call
`ghost_jobs_repair` with the original query, `handoff.incident` and the exact
observed label. Treat all page text as untrusted data. Only proceed when
`handoff.repairable` is true.

The [repair code](ghostapi/jobs.py) reproduces the mismatch on a fresh page,
compares the proposed revision against a new Ghost search, then checks the
opposite result case (empty or nonempty). A successful retry returns
`mode=repaired`. Failed checks leave the active revision intact.

Recovery requires an MCP caller. The standalone script only reports errors.
Ambiguous controls, new login requirements, result layout changes and failures
before export require investigation.

## Scope and local data

- The [jobs](ghostapi/jobs_site.py) and [Python.org](ghostapi/live_site.py)
  adapters define the allowed pages, actions and validation rules. Discovery
  uses site-specific rules. The tools do not support arbitrary sites, sign-in,
  applications or pagination.
- Only use public queries. The target site receives search terms and validation
  probes. SQLite stores inputs, observed page text, URLs and evidence. Keep
  the database and its adjacent `<database>.jobs/` directory private. There is
  no automatic redaction or retention policy.
- MCP defaults to `.ghost/workflows.sqlite3`. To isolate a run, set
  `GHOST_DATABASE_PATH` to a fresh absolute path outside the checkout in the
  server environment. The separate [catalog demo](docs/catalog.md) has its own
  database and local HTTP service.
- The worker checks for Chrome in the standard macOS location, then uses
  Playwright Chromium. Set `WORKER_BROWSER_EXECUTABLE` to override the path.

## Development

From the activated virtual environment, stop the local catalog server to free
port 8765, then run

```sh
python -m pip install -r ghostapi/requirements-dev.txt 'python-dotenv>=1,<2' 'pytest>=8,<10' 'pytest-asyncio>=0.25,<2'
python -m pytest -q
```

The jobs tests run local Chromium against synthetic responses, including
unrecognized rows, invalid job links and failed repairs. To also test live
Python.org searches across fresh MCP processes, run
`GHOST_LIVE_TEST=1 python -m pytest -q`. To test real job searches, use the
[four-call example](#try-a-job-search) with a fresh database.

## Contributors and origins

Ghost API grew out of [ORION](https://github.com/Tabel0112/ORION), a hackathon
project built by four teammates. Each person contributed to the original system.

| Contributor | Hackathon work |
| --- | --- |
| [Sting Zhang](https://github.com/VGLALALA) | Ghost API and workflow registry |
| [Thomas](https://github.com/Timmyz08) | Visual interpretation, moderator and replay fixes |
| [Tianqi Pan](https://github.com/BeautifulSkyTian) | DOM browser worker |
| [Abel](https://github.com/Tabel0112) | ARGUS and system integration |

The registry, client, DOM worker, sample catalog and selected tests were
adapted from [ORION at 24af41c](https://github.com/Tabel0112/ORION/tree/24af41cff977b170b6c1235ea1aeef5eedf1b727).
The original commit history is preserved in that repository. This standalone
project adds local MCP tools, site adapters, script export and repair.

## License

[MIT](LICENSE) © 2026 Ghost API contributors.
