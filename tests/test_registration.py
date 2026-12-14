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
"""Checks how the actions and asset are registered, which is what ends up in manifest.json."""

import pytest

from src.app import app
from src.asset import Asset


def _action(identifier: str) -> dict:
    return app.actions_manager.get_action(identifier).meta.model_dump()


def _datapaths(identifier: str) -> set[str]:
    return {field["data_path"] for field in _action(identifier)["output"]}


def _columns(identifier: str) -> list[tuple[str, str]]:
    fields = [f for f in _action(identifier)["output"] if "column_name" in f]
    fields.sort(key=lambda f: f["column_order"])
    return [(f["column_name"], f["data_path"]) for f in fields]


def test_app_has_the_legacy_actions_and_run_command() -> None:
    assert set(app.actions_manager.get_actions()) == {
        "test_connectivity",
        "post_data",
        "get_data",
        "update_data",
        "delete_data",
        "list_tables",
        # New in the SDK app
        "run_command",
    }


def test_run_command_takes_a_command_and_returns_the_reply() -> None:
    action = _action("run_command")

    assert action["action"] == "run command"
    assert action["type"] == "generic"
    assert action["read_only"] is False
    assert list(action["parameters"]) == ["command", "allow_writes", "timeout"]
    assert action["parameters"]["command"]["required"] is True
    assert action["parameters"]["allow_writes"]["default"] is False
    assert {
        "action_result.data.*.command",
        "action_result.data.*.response.ok",
        "action_result.summary.command",
    } <= _datapaths("run_command")


@pytest.mark.parametrize(
    "identifier, name, action_type, read_only, description",
    [
        ("post_data", "post data", "generic", False, "Add data to the database"),
        ("get_data", "get data", "investigate", True, "Get data from the database"),
        (
            "update_data",
            "update data",
            "generic",
            False,
            "Update documents which match a given filter",
        ),
        (
            "delete_data",
            "delete data",
            "generic",
            False,
            "Delete documents which match a given filter",
        ),
        (
            "list_tables",
            "list tables",
            "investigate",
            True,
            "List all the collections in the database",
        ),
    ],
)
def test_actions_match_legacy(
    identifier, name, action_type, read_only, description
) -> None:
    action = _action(identifier)

    assert action["action"] == name
    assert action["type"] == action_type
    assert action["read_only"] is read_only
    assert action["description"] == description


@pytest.mark.parametrize(
    "identifier", ["post_data", "update_data", "delete_data", "list_tables"]
)
def test_table_actions_render_as_a_table(identifier) -> None:
    assert _action(identifier)["render"] == {"type": "table"}


def test_get_data_keeps_its_custom_widget_and_help_text() -> None:
    action = _action("get_data")

    assert action["render"]["type"] == "custom"
    assert action["render"]["view"].endswith("display_query_results")
    assert action["verbose"] == (
        "By leaving the <b>filter</b> parameter blank, all documents in the "
        "collection will be returned."
    )


@pytest.mark.parametrize(
    "identifier, parameters",
    [
        ("post_data", [("collection", True), ("data", True)]),
        ("get_data", [("collection", True), ("filter", False)]),
        ("update_data", [("collection", True), ("filter", True), ("update", True)]),
        ("delete_data", [("collection", True), ("filter", True)]),
    ],
)
def test_parameters_match_legacy(identifier, parameters) -> None:
    params = _action(identifier)["parameters"]

    assert [(name, p["required"]) for name, p in params.items()] == parameters
    assert params["collection"]["primary"] is True
    assert params["collection"]["contains"] == ["mongodb collection"]
    assert [p["order"] for p in params.values()] == list(range(len(parameters)))


def test_list_tables_takes_no_parameters() -> None:
    assert _action("list_tables")["parameters"] == {}


@pytest.mark.parametrize(
    "identifier, columns",
    [
        # Column names as the app tests' widget checks expect them (upper-cased).
        # SDK tables can't show action_result.status or message, so legacy's
        # Status and Message columns are gone; the counts read the summary
        ("post_data", [("New IDs", "action_result.data.*._id")]),
        ("update_data", [("Modified Count", "action_result.summary.modified_count")]),
        ("delete_data", [("Deleted Count", "action_result.summary.deleted_count")]),
        ("list_tables", [("Collection Name", "action_result.data.*.collection")]),
        ("get_data", []),
    ],
)
def test_table_columns_match_legacy_and_the_app_tests(identifier, columns) -> None:
    assert _columns(identifier) == columns


@pytest.mark.parametrize(
    "identifier, legacy_datapaths",
    [
        (
            "post_data",
            {
                "action_result.parameter.collection",
                "action_result.parameter.data",
                "action_result.data.*._id",
                "action_result.data.*._id.$oid",
                "action_result.status",
                "action_result.message",
            },
        ),
        (
            "get_data",
            {
                "action_result.parameter.collection",
                "action_result.parameter.filter",
                "action_result.data.*._id",
                "action_result.data.*._id.$oid",
            },
        ),
        (
            "update_data",
            {
                "action_result.parameter.filter",
                "action_result.parameter.update",
                "action_result.summary.modified_count",
            },
        ),
        (
            "delete_data",
            {"action_result.parameter.filter", "action_result.summary.deleted_count"},
        ),
        ("list_tables", {"action_result.data.*.collection"}),
    ],
)
def test_legacy_datapaths_are_kept(identifier, legacy_datapaths) -> None:
    assert legacy_datapaths <= _datapaths(identifier)


@pytest.mark.parametrize("identifier", ["update_data", "delete_data"])
def test_update_and_delete_data_store_no_data_rows(identifier) -> None:
    # As legacy: the result is the message and the summary count
    assert not any(p.startswith("action_result.data") for p in _datapaths(identifier))


def test_post_data_rows_hold_only_the_new_id() -> None:
    assert "action_result.data.*.status" not in _datapaths("post_data")


def test_get_data_summary_datapaths() -> None:
    assert {
        "action_result.summary.total_records",
        "action_result.summary.message",
    } <= _datapaths("get_data")


def test_collection_datapaths_are_marked_for_contextual_actions() -> None:
    outputs = {
        f["data_path"]: f.get("contains") for f in _action("list_tables")["output"]
    }

    assert outputs["action_result.data.*.collection"] == ["mongodb collection"]


def test_asset_fields_match_legacy() -> None:
    fields = Asset.model_fields

    assert list(fields) == ["host", "database", "username", "password", "auth_fields"]
    assert fields["host"].is_required()
    assert fields["database"].is_required()
    assert not fields["username"].is_required()
    assert fields["password"].json_schema_extra["sensitive"] is True
    assert not fields["auth_fields"].is_required()


def test_test_connectivity_keeps_the_legacy_description() -> None:
    assert _action("test_connectivity")["description"] == (
        "Validate the asset configuration for connectivity using supplied configuration"
    )
