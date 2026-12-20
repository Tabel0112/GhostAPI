# Local catalog demo

Use Python 3.11+ and a free pair of local ports, 8765 and 8766. From the [repository root](../README.md)
install the dependencies and start the registry.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-mcp.txt 'python-dotenv>=1,<2'
python -m playwright install chromium
python -m ghostapi.api
```

Open [the workflow graph](http://127.0.0.1:8765/graph) or [API docs](http://127.0.0.1:8765/docs).
In a second terminal, from the repository root, run the following with a fresh registry.

```sh
. .venv/bin/activate
python -m Agents.browser_worker.ghost_cli --demo
python -m Agents.browser_worker.ghost_cli --demo --qualify demo-catalog.search_extract 1 --inputs ghostapi/examples/qualification-inputs.json
python -m Agents.browser_worker.ghost_cli --demo --query keyboard --max-price 150
```

1. The first search for headphones up to $150 creates a candidate. If the registry
   already has data, use the returned skill ID and version in the second command.
   If a qualified version already matches, the first search can reuse it directly.
2. Three new browser sessions test changed inputs, including an empty result.
   Look for `qualification.status` equal to `qualified`.
3. The last command should return keyboard records, `ghost.mode` equal to `reuse`
   and zero `metrics.model_calls`. The browser still visits the page.

This demo uses real local Chromium, a controlled catalog and scripted exploration.
It needs no Steel account, model key or ARGUS process. The worker imports the
OpenAI SDK even in scripted mode. Set `WORKER_BROWSER_EXECUTABLE` to override the
browser path. The demo detects a standard macOS Chrome installation.

## Boundaries

- [Registry](../ghostapi/api/service.py) matches sites, operations and compatible
  parameters. A lookup miss returns `explore` with reason `NO_MATCH`.
  [Storage](../ghostapi/api/storage.py) retains versions, evidence and run reports.
  The default database is `ghostapi/ghostapi.sqlite3`. Set `GHOST_DATABASE_PATH`
  before starting the server to isolate separate registries.
- [Worker](../Agents/browser_worker/ghost.py) runs the steps and verifies fresh data.
  `GHOST_API_URL` defaults to http://127.0.0.1:8765 for the demo CLI.
  Failed validation prevents qualification. A task can succeed with
  `ghost.candidate_skipped` when its trace cannot be generalized.
- Keep the unauthenticated API local and use synthetic data. Evidence can contain
  page text, URLs and inputs. This snapshot has no redaction or retention policy.
- The included CLI supports the local catalog. Its legacy arbitrary request flag
  still requires Steel. Hosted execution, the visual fallback, automatic site
  discovery and the Python.org MCP tools are separate from the catalog demo. The default
  non-demo reasoner can call a paid model on a miss when credentials are supplied.
