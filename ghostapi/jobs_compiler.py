"""Compile a qualified U of T jobs workflow into a standalone Playwright script."""

import json
from pathlib import Path


def _label(value):
    if (
        type(value) is not str
        or not 1 <= len(value) <= 80
        or not value.isprintable()
        or " ".join(value.split()) != value
    ):
        raise ValueError("Expected a single printable label of 1–80 characters")
    return value


def _control(step, role):
    target = step["target"]
    if (
        target["strategy"] != "semantic"
        or target["role"] != role
        or target.get("path") is not None
        or target.get("description") is not None
    ):
        raise ValueError("Unsupported search control")
    return _label(target["label"])


def _recipe(workflow):
    if (
        workflow["status"] != "qualified"
        or workflow["skill_id"] != "jobs.utoronto.ca.search_extract"
        or type(workflow["version"]) is not int
        or workflow["version"] < 1
    ):
        raise ValueError("A qualified jobs workflow is required")
    definition = workflow["definition"]
    if (
        definition["schema_version"] != "0.2"
        or definition["site_id"] != "jobs.utoronto.ca"
        or definition["operation"] != "search_extract"
        or definition["output_schema_id"] != "utoronto-jobs-top3.v1"
        or definition["preconditions"] != ["start_url=https://jobs.utoronto.ca/search/"]
        or definition["input_schema"]
        != {
            "query": {
                "type": "string",
                "required": True,
                "minimum": None,
                "maximum": None,
            }
        }
        or sorted(definition["required_outputs"]) != ["title", "url"]
        or sorted(definition["allowed_actions"]) != ["click", "extract", "fill"]
    ):
        raise ValueError("Unsupported jobs schema")
    fill, click, extract = definition["steps"]
    if (
        fill["action"] != "fill"
        or fill["value"] != {"parameter": "query"}
        or fill["expected_state"] != {"change": "value_equals"}
        or click["action"] != "click"
        or click["value"] is not None
        or click["expected_state"] != {"change": "results_ready"}
        or extract["action"] != "extract"
        or extract["value"] is not None
        or extract["target"] is not None
    ):
        raise ValueError("Expected a parameterized fill, click and extract")
    state = extract["expected_state"]
    link = {"tag": "a", "role": "link", "attributes": {}}
    if (
        set(state) != {"change", "fields"}
        or state["change"] != "unchanged"
        or sorted(state["fields"], key=lambda item: item["field"])
        != [
            {"field": "title", "attribute": "text", "target": link},
            {"field": "url", "attribute": "href", "target": link},
        ]
    ):
        raise ValueError("Expected title and URL from the same job link")
    fields = {item["field"]: item["attribute"] for item in state["fields"]}
    return _control(fill, "textbox"), _control(click, "button"), fields


def compile_jobs(workflow: dict, *, submit_label: str | None = None) -> str:
    """Embed only validated string literals. Never include trace data or example queries."""
    try:
        keyword, submit, fields = _recipe(workflow)
    except (KeyError, TypeError, AttributeError, IndexError) as err:
        raise ValueError("Invalid jobs workflow") from err
    if submit_label is not None:
        submit = _label(submit_label)
    template = Path(__file__).with_name("jobs_template.py").read_text(encoding="utf-8")
    recipe = json.dumps([keyword, submit, fields], ensure_ascii=False)
    return template.replace("# INSERT RECIPE", "KEYWORD, SUBMIT, FIELDS = " + recipe, 1)
