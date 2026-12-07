# Copyright (c) 2018-2026 Splunk Inc.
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

"""Checks the make request action, which runs a MongoDB database command.

mongomock only implements the ping command, so the other tests replace
Database.command with a fake that records the command and returns a reply.
"""

import json
from typing import Any

import mongomock
import pytest
from bson import ObjectId
from pymongo import _csot
from pymongo.errors import OperationFailure
from pymongo.read_preferences import SecondaryPreferred
from soar_sdk.exceptions import ActionFailure

from src.actions.make_request import (
    MongoMakeRequestParams,
    make_request,
    make_request_action,
)

from src.consts import (
    MAKE_REQUEST_CLOSE_CURSOR_TIMEOUT,
    MAKE_REQUEST_READ_ONLY_COMMANDS,
)

from .conftest import raise_error

OID = "65a1b2c3d4e5f60718293a4b"  # pragma: allowlist secret


def _params(**overrides: Any) -> MongoMakeRequestParams:
    # None means "left blank", which reaches the action as a missing field
    values = {"http_method": "POST", "endpoint": "count", **overrides}
    return MongoMakeRequestParams(
        **{name: value for name, value in values.items() if value is not None}
    )


@pytest.fixture
def commands(mongo, monkeypatch) -> list[dict[str, Any]]:
    """Replace Database.command; returns the commands the action sent."""
    sent: list[dict[str, Any]] = []

    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        sent.append(dict(command))
        return {"n": 2, "_id": ObjectId(OID), "ok": 1.0}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)
    return sent


def test_ping_runs_against_the_server(mongo, soar, asset) -> None:
    # The real mongomock ping, end to end through the asset's client
    output = make_request(_params(http_method="GET", endpoint="ping"), soar, asset)

    assert output.status_code == 200
    assert json.loads(output.response_body) == {"ok": 1.0}
    assert mongo.clients[-1].closed


def test_command_value_and_options_come_from_the_body(commands, soar, asset) -> None:
    make_request(
        _params(body='{"count": "people", "query": {"age": {"$gt": 30}}}'),
        soar,
        asset,
    )

    assert commands == [{"count": "people", "query": {"age": {"$gt": 30}}}]
    # MongoDB reads the first key as the command
    assert next(iter(commands[0])) == "count"


def test_command_name_is_first_even_when_the_body_lists_it_later(
    commands, soar, asset
) -> None:
    make_request(_params(body='{"query": {}, "count": "people"}'), soar, asset)

    assert list(commands[0]) == ["count", "query"]
    assert commands[0]["count"] == "people"


def test_command_value_defaults_to_1(commands, soar, asset) -> None:
    make_request(_params(http_method="GET", endpoint="dbStats"), soar, asset)

    assert commands == [{"dbStats": 1}]


def test_body_key_in_another_case_is_merged(commands, soar, asset) -> None:
    # Otherwise MongoDB would get both {"dbstats": 1, "dbStats": 1}
    make_request(
        _params(
            http_method="GET", endpoint="dbstats", body='{"dbStats": 1, "scale": 1024}'
        ),
        soar,
        asset,
    )

    assert commands == [{"dbstats": 1, "scale": 1024}]


def test_body_is_read_as_extended_json(commands, soar, asset) -> None:
    make_request(
        _params(
            http_method="GET",
            endpoint="find",
            body=f'{{"find": "people", "filter": {{"_id": {{"$oid": "{OID}"}}}}}}',
        ),
        soar,
        asset,
    )

    assert commands[0]["filter"] == {"_id": ObjectId(OID)}


def test_reply_is_returned_as_extended_json(commands, soar, asset) -> None:
    output = make_request(_params(body='{"count": "people"}'), soar, asset)

    assert output.status_code == 200
    assert json.loads(output.response_body) == {
        "n": 2,
        "_id": {"$oid": OID},
        "ok": 1.0,
    }


def test_endpoint_whitespace_is_ignored(commands, soar, asset) -> None:
    make_request(_params(endpoint="  count  ", body='{"count": "p"}'), soar, asset)

    assert commands == [{"count": "p"}]


@pytest.mark.parametrize(
    "endpoint",
    ["", "   ", '{"count": "people"}', "/count", "$count", "count people", "1count"],
)
def test_invalid_command_names_are_rejected(commands, soar, asset, endpoint) -> None:
    with pytest.raises(ActionFailure, match="Invalid endpoint"):
        make_request(_params(endpoint=endpoint), soar, asset)

    assert commands == []


@pytest.mark.parametrize("body", ['["count", "people"]', '"people"', "3"])
def test_body_must_be_an_object(commands, soar, asset, body) -> None:
    with pytest.raises(ActionFailure, match="body must be a JSON object"):
        make_request(_params(body=body), soar, asset)

    assert commands == []


def test_invalid_json_body_is_rejected(commands, soar, asset) -> None:
    with pytest.raises(ActionFailure, match="Unable to load body"):
        make_request(_params(body="{not json"), soar, asset)

    assert commands == []


@pytest.mark.parametrize(
    "endpoint, body",
    [
        ("find", '{"find": "people"}'),
        ("count", '{"count": "people"}'),
        ("distinct", '{"distinct": "people", "key": "name"}'),
        (
            "aggregate",
            '{"aggregate": "people", "pipeline": [{"$match": {}}], "cursor": {}}',
        ),
        ("listCollections", None),
        ("listIndexes", '{"listIndexes": "people"}'),
        ("collStats", '{"collStats": "people"}'),
        ("serverStatus", None),
        ("buildInfo", None),
        ("hello", None),
        ("connectionStatus", None),
    ],
)
def test_get_runs_read_only_commands(commands, soar, asset, endpoint, body) -> None:
    make_request(_params(http_method="GET", endpoint=endpoint, body=body), soar, asset)

    assert len(commands) == 1


@pytest.mark.parametrize(
    "endpoint, body",
    [
        ("insert", '{"insert": "people", "documents": [{"a": 1}]}'),
        ("delete", '{"delete": "people", "deletes": [{"q": {}, "limit": 0}]}'),
        ("drop", '{"drop": "people"}'),
        ("dropDatabase", None),
        ("createUser", '{"createUser": "x", "pwd": "y", "roles": []}'),
    ],
)
def test_get_rejects_write_commands(commands, soar, asset, endpoint, body) -> None:
    with pytest.raises(ActionFailure, match="not a read-only command"):
        make_request(
            _params(http_method="GET", endpoint=endpoint, body=body), soar, asset
        )

    assert commands == []


@pytest.mark.parametrize("stage", ['{"$out": "copy"}', '{"$merge": {"into": "copy"}}'])
def test_get_rejects_an_aggregate_that_writes(commands, soar, asset, stage) -> None:
    body = f'{{"aggregate": "people", "pipeline": [{{"$match": {{}}}}, {stage}], "cursor": {{}}}}'

    with pytest.raises(ActionFailure, match=r"\$out or \$merge"):
        make_request(
            _params(http_method="GET", endpoint="aggregate", body=body), soar, asset
        )

    assert commands == []


def test_post_runs_write_commands(commands, soar, asset) -> None:
    make_request(
        _params(
            endpoint="createIndexes",
            body='{"createIndexes": "people", "indexes": [{"key": {"name": 1}, "name": "name_1"}]}',
        ),
        soar,
        asset,
    )

    assert next(iter(commands[0])) == "createIndexes"


def test_post_runs_an_aggregate_with_out(commands, soar, asset) -> None:
    body = '{"aggregate": "people", "pipeline": [{"$out": "copy"}], "cursor": {}}'

    make_request(_params(endpoint="aggregate", body=body), soar, asset)

    assert len(commands) == 1


def test_lowercase_method_is_accepted(commands, soar, asset) -> None:
    make_request(_params(http_method="get", endpoint="ping"), soar, asset)

    assert commands == [{"ping": 1}]


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
def test_other_methods_are_rejected(commands, soar, asset, method) -> None:
    with pytest.raises(ActionFailure, match="Unsupported method"):
        make_request(_params(http_method=method), soar, asset)

    assert commands == []


@pytest.mark.parametrize(
    "field, value",
    [("headers", '{"X-Test": "1"}'), ("query_parameters", "a=1")],
)
def test_http_only_fields_are_rejected(commands, soar, asset, field, value) -> None:
    with pytest.raises(ActionFailure, match=f"{field} is not used"):
        make_request(_params(**{field: value}), soar, asset)

    assert commands == []


@pytest.mark.parametrize("value", [None, "", "  "])
def test_blank_http_only_fields_are_fine(commands, soar, asset, value) -> None:
    # SOAR sends empty optional fields as None, and some playbooks send ""
    make_request(_params(headers=value, query_parameters=value), soar, asset)

    assert len(commands) == 1


def test_verify_ssl_is_ignored(commands, soar, asset) -> None:
    make_request(_params(verify_ssl=False), soar, asset)

    assert len(commands) == 1


@pytest.mark.parametrize("timeout", [0, -5])
def test_timeout_must_be_positive(commands, soar, asset, timeout) -> None:
    with pytest.raises(ActionFailure, match="timeout must be greater than zero"):
        make_request(_params(timeout=timeout), soar, asset)

    assert commands == []


def test_timeout_limits_the_command(mongo, monkeypatch, soar, asset) -> None:
    # pymongo.timeout() sets a limit that every operation inside it reads
    seen: list[float | None] = []

    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        seen.append(_csot.get_timeout())
        return {"ok": 1.0}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)

    make_request(_params(timeout=7), soar, asset)
    # No timeout: no pymongo.timeout() block, so a timeoutMS in the asset's
    # JSON authentication fields still applies
    make_request(_params(), soar, asset)

    assert seen == [7, None]


def test_server_error_fails_the_action(mongo, monkeypatch, soar, asset) -> None:
    monkeypatch.setattr(
        mongomock.Database,
        "command",
        raise_error(OperationFailure("no such command: 'cuont'", code=59)),
    )

    with pytest.raises(
        ActionFailure, match="Error running the cuont command: no such command"
    ):
        make_request(_params(endpoint="cuont"), soar, asset)

    assert mongo.clients[-1].closed


def test_action_result_has_status_code_summary_and_message(
    commands, soar, asset
) -> None:
    result = make_request_action(
        _params(http_method="GET", endpoint="count", body='{"count": "people"}'),
        soar,
        asset,
    )

    assert result.get_status() is True
    assert result.get_message() == "Ran the count command"
    assert result.get_summary() == {"status_code": 200}
    [row] = result.get_data()
    assert row["status_code"] == 200
    assert json.loads(row["response_body"])["n"] == 2
    assert result.get_param()["endpoint"] == "count"


def test_failed_action_keeps_its_parameters(commands, soar, asset) -> None:
    # The SDK's own failure result has no parameters, so the results table
    # would show an empty row
    result = make_request_action(
        _params(http_method="GET", endpoint="drop", body='{"drop": "people"}'),
        soar,
        asset,
    )

    assert result.get_status() is False
    assert "not a read-only command" in result.get_message()
    assert result.get_param()["endpoint"] == "drop"
    assert result.get_param()["body"] == '{"drop": "people"}'
    assert result.get_data() == []


def test_read_only_command_list_is_exactly_the_documented_one() -> None:
    # Adding a command here lets GET run it: it must only read
    assert (
        frozenset(
            {
                "aggregate",
                "buildinfo",
                "collstats",
                "connectionstatus",
                "count",
                "dbstats",
                "distinct",
                "find",
                "hello",
                "listcollections",
                "listindexes",
                "ping",
                "serverstatus",
            }
        )
        == MAKE_REQUEST_READ_ONLY_COMMANDS
    )


@pytest.mark.parametrize(
    "endpoint",
    ["mapReduce", "findAndModify", "update", "createIndexes", "explain", "eval"],
)
def test_get_rejects_other_commands_that_can_write(
    commands, soar, asset, endpoint
) -> None:
    with pytest.raises(ActionFailure, match="not a read-only command"):
        make_request(_params(http_method="GET", endpoint=endpoint), soar, asset)

    assert commands == []


@pytest.fixture
def reply(mongo, monkeypatch) -> dict[str, Any]:
    """Make Database.command return this dict; tests fill it in. Records calls."""
    answer: dict[str, Any] = {"ok": 1.0}
    answer["_calls"] = []

    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        answer["_calls"].append((command, args, kwargs))
        return {k: v for k, v in answer.items() if k != "_calls"}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)
    return answer


def test_write_errors_fail_the_action(reply, soar, asset) -> None:
    # MongoDB answers ok: 1 and lists each rejected document in writeErrors
    reply.update(
        n=0,
        writeErrors=[
            {"index": 0, "code": 11000, "errmsg": "E11000 duplicate key error"},
            {"index": 1, "code": 11000, "errmsg": "E11000 duplicate key error"},
        ],
    )

    with pytest.raises(
        ActionFailure,
        match=r"Error running the insert command: E11000 duplicate key error "
        r"\(and 1 more\)\. 0 document\(s\) written\.$",
    ):
        make_request(
            _params(
                endpoint="insert",
                body='{"insert": "p", "documents": [{"_id": 1}, {"_id": 1}]}',
            ),
            soar,
            asset,
        )


def test_write_error_message_leaves_out_the_rest_of_the_reply(
    reply, soar, asset
) -> None:
    # Real replies also carry $clusterTime with a signature, which only makes
    # the message hard to read
    reply.update(
        n=0,
        writeErrors=[{"index": 0, "code": 11000, "errmsg": "E11000 duplicate key"}],
        **{"$clusterTime": {"signature": {"keyId": 7662852930357166118}}},
    )

    with pytest.raises(ActionFailure) as error:
        make_request(_params(endpoint="insert", body='{"insert": "p"}'), soar, asset)

    assert "$clusterTime" not in str(error.value)
    assert "keyId" not in str(error.value)


def test_write_concern_error_fails_the_action(reply, soar, asset) -> None:
    reply.update(
        n=1,
        writeConcernError={"code": 64, "errmsg": "waiting for replication timed out"},
    )

    with pytest.raises(
        ActionFailure, match="write concern error: waiting for replication timed out"
    ):
        make_request(
            _params(endpoint="insert", body='{"insert": "p", "documents": [{}]}'),
            soar,
            asset,
        )


def test_bulk_write_errors_fail_the_action(reply, soar, asset) -> None:
    # bulkWrite (MongoDB 8.0+) answers ok: 1 and counts failures in nErrors
    reply.update(
        nErrors=1,
        nInserted=0,
        cursor={
            "id": 0,
            "ns": "admin.$cmd.bulkWrite",
            "firstBatch": [
                {"ok": 0.0, "idx": 0, "code": 11000, "errmsg": "E11000 duplicate key"}
            ],
        },
    )

    with pytest.raises(
        ActionFailure,
        match=r"bulkWrite command: 1 operation\(s\) failed, the first with: E11000",
    ):
        make_request(
            _params(
                endpoint="bulkWrite",
                body='{"ops": [{"insert": 0, "document": {"_id": 1}}], '
                '"nsInfo": [{"ns": "soar.people"}]}',
            ),
            soar,
            asset,
        )


def test_bulk_write_without_errors_succeeds(reply, soar, asset) -> None:
    reply.update(nErrors=0, nInserted=1, cursor={"id": 0, "ns": "x", "firstBatch": []})

    output = make_request(_params(endpoint="bulkWrite"), soar, asset)

    assert output.status_code == 200


def test_get_uses_the_assets_read_preference(reply, monkeypatch, soar, asset) -> None:
    # mongomock ignores readPreference in the client options, so set it here
    monkeypatch.setattr(
        mongomock.Database,
        "read_preference",
        property(lambda self: SecondaryPreferred()),
    )

    make_request(_params(http_method="GET", endpoint="dbStats"), soar, asset)

    [(_, _, kwargs)] = reply["_calls"]
    assert kwargs["read_preference"] == SecondaryPreferred()


def test_post_reads_from_the_primary(reply, soar, asset) -> None:
    make_request(_params(endpoint="dbStats"), soar, asset)

    [(_, _, kwargs)] = reply["_calls"]
    assert "read_preference" not in kwargs


def test_open_cursor_is_closed(reply, soar, asset) -> None:
    reply.update(
        cursor={"id": 123456, "ns": "soar.people.archive", "firstBatch": [{"a": 1}]}
    )

    output = make_request(
        _params(http_method="GET", endpoint="find", body='{"find": "people.archive"}'),
        soar,
        asset,
    )

    # Sent with the same read preference as the find, so it reaches that server
    [(_, _, find_kwargs), (name, args, kwargs)] = reply["_calls"]
    assert (name, args, kwargs) == (
        "killCursors",
        ("people.archive",),
        {"cursors": [123456], **find_kwargs},
    )
    assert "read_preference" in kwargs
    # The reply still has the first batch
    assert json.loads(output.response_body)["cursor"]["firstBatch"] == [{"a": 1}]


def test_exhausted_cursor_is_not_closed_again(reply, soar, asset) -> None:
    reply.update(cursor={"id": 0, "ns": "soar.people", "firstBatch": []})

    make_request(
        _params(http_method="GET", endpoint="find", body='{"find": "people"}'),
        soar,
        asset,
    )

    assert len(reply["_calls"]) == 1


def test_closing_a_cursor_has_a_short_time_limit(
    mongo, monkeypatch, soar, asset
) -> None:
    # A command that already ran must not wait on an unreachable server
    limits = []

    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        limits.append((command, _csot.get_timeout()))
        return {"ok": 1.0, "cursor": {"id": 7, "ns": "soar.people", "firstBatch": []}}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)

    make_request(
        _params(http_method="GET", endpoint="find", body='{"find": "people"}'),
        soar,
        asset,
    )

    assert limits[1] == ("killCursors", MAKE_REQUEST_CLOSE_CURSOR_TIMEOUT)


def test_failure_to_close_a_cursor_is_ignored(mongo, monkeypatch, soar, asset) -> None:
    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if command == "killCursors":
            raise OperationFailure("cursor not found")
        return {"ok": 1.0, "cursor": {"id": 7, "ns": "soar.people", "firstBatch": []}}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)

    output = make_request(
        _params(http_method="GET", endpoint="find", body='{"find": "people"}'),
        soar,
        asset,
    )

    assert output.status_code == 200
