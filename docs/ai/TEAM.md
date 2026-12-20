# Ghost API handoff

## Standalone local baseline

Local main, before the first commit. See the [setup and demo](../../README.md).
Source files come from ORION 24af41c. The upstream changes through 5bb8e24
only affect the project README and diagram. Preserve the team source attribution.
The existing Bots checkout remains separate.

- Imported ghostapi/api, client, the DOM worker and selected tests. Worker defaults
  to local Chromium. Session handling loads the Steel SDK only on provider paths.
  The local demo uses scripted decisions and the controlled catalog.
- Python 3.13, installed macOS Chrome, temporary SQLite, system packages and cached
  pytest-asyncio. All 83 selected tests passed without Steel installed. This
  was a source checkout test, not a fresh package installation.
- Separate CLI check with a fresh registry and local HTTP service created v1,
  qualified it with result counts 1, 1 and 0, then restarted the registry.
  With a new query and a fixture price changed from 89 to 84 in a temporary copy,
  replay read 84 USD with zero worker model calls.

## Python.org search through Codex MCP

Local main, before first commit. [Setup and limits](../../README.md).
The stdio launcher run_mcp.py serves ghost_learn and ghost_run via
ghostapi/mcp_server.py. The Python.org adapter in ghostapi/live_site.py
restricts browser access to the public GET search page. The DOM observer
supports scoped observations and explicit empty-state text. The runner
excludes deterministic decisions from model-call counts.

- Confirmed registration with codex mcp get ghost. Used Codex App Server
  mcpServer/tool/call directly from ephemeral sessions. This tests protocol
  integration, without measuring model tool choice or Codex token usage.
- Initial v1 remained a candidate after two post-click failures. A later
  ghost_run returned NO_MATCH without browser actions. Added a wait for
  the expected query URL and visible results list before reading the DOM.
- v2 learned asyncio (20 results). Qualification returned 20, 1 and 0 for
  pathlib, dataclasses and pygzqnotarealpackage. Total tool time 8681 ms,
  including qualification. A fresh Codex server called ghost_run once for
  sqlite3 and reused v2 in 1887 ms. All nine checks passed. A separate HTTP
  read and HTML parser matched all four ordered titles and URLs. Both paths
  used three browser actions per search and no worker model.
- With GHOST_LIVE_TEST=1 the full suite passed 99 tests, including an
  independent empty-registry run across two stdio processes. Python 3.13,
  local Chrome, system packages and cached pytest-asyncio. Installation in a
  clean environment remains unverified.
- Scope is a preconfigured site with a rule-based exploration policy. The
  next experiment is to let a caller guide discovery on an unseen form and
  compare total cost against ordinary browser control over repeated tasks.
  No claim of general website learning, auto-repair or token savings.

## U of T jobs export and repair trial

Local main, before first commit. [Usage and scope](../../README.md#try-a-job-search).
Added ghost_jobs and ghost_jobs_repair in ghostapi/mcp_server.py. The jobs_site
adapter shares public search controls with live_site and scoped DOM observation
in Agents/browser_worker/browser/observe.js. jobs.py manages activation and
incident checks. jobs_compiler.py renders jobs_template.py. Tests are in
`tests/test_jobs*.py` and `tests/test_mcp*.py`. Export directories stay local.

- Live Codex App Server MCP, fresh SQLite. Data qualified with 3, 3 and 0
  records. Developer reused once. Research activated r1 after two reuses
  and exact result comparison plus an empty probe. Engineering and an empty
  query used Playwright. A copy of the prior experiment's DB promoted on
  reuse ten with Coordinator and produced identical source. Standalone
  python -I succeeded for Software without importing the repository.
- In an isolated copy, changed the submit value in live HTML before delivery
  to Chrome. Finance stopped at click with submit_label_mismatch. The calling
  Codex session supplied the observed Find current openings value via MCP.
  The tool reran Finance, checked fresh discovery and a negative probe, then
  activated script r2. After restart Manager and an empty term used r2.
  The old script and original workflow stayed intact.
- Repeated Data, Analyst, Research and Software via the registered ghost
  server. Its local registry has a qualified jobs workflow and real-site
  r1 alongside the original Python.org versions. Across the trials all 14
  successful calls matched separate HTTP reads parsed with BeautifulSoup,
  covering 36 ordered title/URL pairs and two empty responses. One additional
  failure was the intentional simulated change.
- The caller invoked the tools directly. Model routing, unattended repair,
  changes beyond a unique submit rename and net cost savings remain unverified.
  Next compare end-to-end costs for identical queries, including activation
  checks and repairs, before expanding this experiment to additional sites.
- Full pytest with GHOST_LIVE_TEST=1 passed 120 tests in 188.95 s, including
  Python.org live MCP and simulated jobs promotion, refusal and recovery.
  Local macOS Chrome, Python 3.13, temporary SQLite, installed packages and
  cached pytest-asyncio. A clean install remains untested.

## First standalone release

Branch `main`, initial commit. [Setup and scope](../../README.md) · [Catalog](../catalog.md).

- Independent review found two ways to return misleading records before
  script export. In ghostapi/jobs_site.py, reject unfamiliar table rows and
  require job URLs to match the job path. Accept both button and input submit
  elements during discovery. The revised site contract requires a new
  qualification. The original workflows remain in the local registry.
- ghostapi/jobs_compiler.py preserves Unicode labels, including emoji.
  .gitignore excludes export directories for custom database names.
  Regression tests in tests/test_jobs.py and tests/test_jobs_compiler.py
  cover changed rows, invalid links, renamed buttons and Unicode labels.
- Retested the registered MCP with U of T after the changes. Data qualified
  workflow v2. Developer and Research reused it, and Research activated
  the export. Engineering and an empty term used Playwright. An independent
  HTML read matched the twelve ordered job pairs and the empty result.
- Documented the public tools and contributors in README.md and added LICENSE.
  Remaining limits include hand-written site adapters, caller-driven repair
  and unmeasured end-to-end savings. Compare those costs before adding sites.
- Fresh Python 3.13 virtual environment with the documented requirements,
  local macOS Chrome and a temporary SQLite database. pip check passed.
  GHOST_LIVE_TEST=1 python -m pytest -q passed all 121 tests in 115.54 s,
  including live Python.org stdio. Starlette emitted a deprecation warning
  for an AnyIO alias. The test runner also warned about its future default
  fixture loop scope. No dependencies were changed.
