# Copyright (c) 2026 Splunk Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Checks the get data widget: the view handler and the HTML template."""

import subprocess
import sys
from pathlib import Path
from typing import Any

from soar_sdk.action_results import ActionResult

from src.actions.get_data import GetDataOutput
from src.app import app
from src.views.get_data import display_query_results

DOCS = [
    {"_id": {"$oid": "5a345b47f059c578423564b4"}, "key1": "one", "Zeta": 1},
    {"_id": 2, "key1": "two", "nested": {"a": [1, 2]}, "empty": None},
]


def _outputs(docs: list[dict[str, Any]]) -> list[GetDataOutput]:
    # As the SDK gives them to the view: validated from the stored results
    return [
        GetDataOutput.model_validate(
            GetDataOutput.model_validate(d).model_dump(by_alias=True)
        )
        for d in docs
    ]


def test_columns_are_every_field_sorted_ignoring_case() -> None:
    context = display_query_results.__wrapped__(_outputs(DOCS))

    # Same as legacy: the union of all documents' fields, sorted by name
    assert context["headers"] == ["_id", "empty", "key1", "nested", "Zeta"]


def test_cells_show_nested_values_as_json_and_missing_ones_empty() -> None:
    context = display_query_results.__wrapped__(_outputs(DOCS))

    assert context["rows"] == [
        [
            '{"$oid": "5a345b47f059c578423564b4"}',  # pragma: allowlist secret
            "",
            "one",
            "",
            "1",
        ],
        ["2", "", "two", '{"a": [1, 2]}', ""],
    ]


def test_documents_without_id_get_no_id_column() -> None:
    # For example from a view that leaves _id out: same columns as legacy
    context = display_query_results.__wrapped__(_outputs([{"key1": "one"}]))

    assert context == {"headers": ["key1"], "rows": [["one"]]}


def test_no_documents_gives_no_rows() -> None:
    assert display_query_results.__wrapped__([]) == {"headers": [], "rows": []}


def _render_like_soar(docs: list[dict[str, Any]]) -> str:
    """Render the widget the way SOAR does: through the SDK wrapper, from stored results."""
    action = app.actions_manager.get_action("get_data")
    result = ActionResult(
        status=True, message="", param={"collection": "mongotable", "filter": ""}
    )
    for doc in docs:
        result.add_data(GetDataOutput.model_validate(doc).model_dump(by_alias=True))
    runs = [({"total_objects": 1, "total_objects_successful": 1}, [result])]
    context = {
        "QS": {},
        "container": 123,
        "app": 456,
        "no_connection": False,
        "google_maps_key": False,
    }
    return action.meta.view_handler("get_data", runs, context)


def test_template_renders_the_table() -> None:
    html = _render_like_soar(DOCS)

    assert "Rendering Failed" not in html
    assert "Error in view" not in html
    assert "<th>key1</th>" in html
    assert "<td>two</td>" in html
    assert "No data found" not in html


def test_template_escapes_document_values() -> None:
    # Documents hold data from anywhere, so values must not become HTML
    html = _render_like_soar([{"_id": 1, "note": "<script>alert(1)</script>"}])

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_template_says_when_nothing_was_found() -> None:
    assert "No data found" in _render_like_soar([])


SOAR_VIEW_CALL = """
from src.views.get_data import display_query_results
from soar_sdk.action_results import ActionResult

result = ActionResult(status=True, message="", param={"collection": "people"})
result.add_data({"_id": {"$oid": "5a345b47f059c578423564b4"}, "name": "alice"})
summary = {"total_objects": 1, "total_objects_successful": 1}
context = {"QS": {}, "container": 1, "app": 1, "no_connection": False, "google_maps_key": False}
print(display_query_results("get data", [(summary, [result])], context))
"""


def test_soar_can_import_and_render_the_view_on_its_own() -> None:
    # SOAR imports the manifest's view path (src.views.get_data) in a fresh
    # process without importing src.app first. That import used to fail with
    # a circular import, which left the widget blank.
    project_root = Path(__file__).resolve().parent.parent
    run = subprocess.run(
        [sys.executable, "-c", SOAR_VIEW_CALL],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert "mongodb-display-record" in run.stdout
    assert "alice" in run.stdout
    assert "Error" not in run.stdout
