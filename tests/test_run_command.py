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

"""Checks the run command action, which runs a MongoDB database command.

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

from src.actions.run_command import (
    RunCommandParams,
    run_command,
    run_command_action,
)
from src.consts import (
    RUN_COMMAND_CLOSE_CURSOR_TIMEOUT,
    RUN_COMMAND_READ_ONLY_COMMANDS,
)

from .conftest import raise_error

OID = "65a1b2c3d4e5f60718293a4b"  # pragma: allowlist secret


def _params(command: str = '{"count": "people"}', **overrides: Any):
    # None means "left blank", which reaches the action as a missing field
    values = {"command": command, **overrides}
    return RunCommandParams(
        **{name: value for name, value in values.items() if value is not None}
    )


def _write(command: str, **overrides: Any) -> RunCommandParams:
    return _params(command, allow_writes=True, **overrides)


def _reply(output) -> dict[str, Any]:
    return output.model_dump(by_alias=True)["response"]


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
    output = run_command(_params('{"ping": 1}'), soar, asset)

    assert output.command == "ping"
    assert _reply(output) == {"ok": 1.0}
    assert mongo.clients[-1].closed


def test_command_is_sent_as_given(commands, soar, asset) -> None:
    run_command(
        _params('{"count": "people", "query": {"age": {"$gt": 30}}}'), soar, asset
    )

    assert commands == [{"count": "people", "query": {"age": {"$gt": 30}}}]
    # MongoDB reads the first key as the command
    assert next(iter(commands[0])) == "count"


def test_command_is_read_as_extended_json(commands, soar, asset) -> None:
    run_command(
        _params(f'{{"find": "people", "filter": {{"_id": {{"$oid": "{OID}"}}}}}}'),
        soar,
        asset,
    )

    assert commands[0]["filter"] == {"_id": ObjectId(OID)}


def test_reply_is_returned_as_extended_json(commands, soar, asset) -> None:
    output = run_command(_params(), soar, asset)

    assert output.command == "count"
    # Every reply field is kept, not only ok
    assert _reply(output) == {"n": 2, "_id": {"$oid": OID}, "ok": 1.0}


def test_internal_fields_are_left_out_of_the_reply(reply, soar, asset) -> None:
    # MongoDB adds these for its own bookkeeping (clocks, replica set elections);
    # playbooks don't use them. Values as Atlas sent them for an insert
    reply.update(
        n=1,
        operationTime={"t": 1796883364, "i": 19},
        opTime={"ts": {"t": 1797153646, "i": 17}, "t": 748},
        electionId=ObjectId("7fffffff00000000000002ec"),
        **{"$clusterTime": {"signature": {"keyId": 7662837245136601135}}},
    )

    output = run_command(_write('{"insert": "p", "documents": [{}]}'), soar, asset)

    assert _reply(output) == {"n": 1, "ok": 1.0}


@pytest.mark.parametrize(
    "command",
    ['{"/count": 1}', '{"$count": 1}', '{"count people": 1}', '{"1count": 1}'],
)
def test_invalid_command_names_are_rejected(commands, soar, asset, command) -> None:
    with pytest.raises(ActionFailure, match="Invalid command name"):
        run_command(_write(command), soar, asset)

    assert commands == []


@pytest.mark.parametrize("command", ['["count", "people"]', '"people"', "3", "{}"])
def test_command_must_be_a_non_empty_object(commands, soar, asset, command) -> None:
    with pytest.raises(ActionFailure, match="command must be a JSON object"):
        run_command(_write(command), soar, asset)

    assert commands == []


def test_invalid_json_is_rejected(commands, soar, asset) -> None:
    with pytest.raises(ActionFailure, match="Unable to load command"):
        run_command(_params("{not json"), soar, asset)

    assert commands == []


@pytest.mark.parametrize(
    "command",
    [
        '{"find": "people"}',
        '{"count": "people"}',
        '{"distinct": "people", "key": "name"}',
        '{"aggregate": "people", "pipeline": [{"$match": {}}], "cursor": {}}',
        '{"listCollections": 1}',
        '{"listIndexes": "people"}',
        '{"collStats": "people"}',
        '{"dbStats": 1}',
        '{"dbstats": 1}',
        '{"serverStatus": 1}',
        '{"buildInfo": 1}',
        '{"hello": 1}',
        '{"connectionStatus": 1}',
    ],
)
def test_read_only_commands_run_without_allow_writes(
    commands, soar, asset, command
) -> None:
    run_command(_params(command), soar, asset)

    assert len(commands) == 1


@pytest.mark.parametrize(
    "command",
    [
        '{"insert": "people", "documents": [{"a": 1}]}',
        '{"delete": "people", "deletes": [{"q": {}, "limit": 0}]}',
        '{"drop": "people"}',
        '{"dropDatabase": 1}',
        '{"createUser": "x", "roles": []}',
        '{"mapReduce": "people"}',
        '{"findAndModify": "people"}',
        '{"update": "people"}',
        '{"createIndexes": "people"}',
        # Not writes, but not on the list either: anything off the list needs it
        '{"explain": {"count": "people"}}',
        '{"listDatabases": 1}',
        '{"eval": "1"}',
    ],
)
def test_commands_off_the_read_only_list_need_allow_writes(
    commands, soar, asset, command
) -> None:
    with pytest.raises(ActionFailure, match="not on the list of read-only commands"):
        run_command(_params(command), soar, asset)

    assert commands == []


@pytest.mark.parametrize("stage", ['{"$out": "copy"}', '{"$merge": {"into": "copy"}}'])
def test_an_aggregate_that_writes_needs_allow_writes(
    commands, soar, asset, stage
) -> None:
    command = f'{{"aggregate": "people", "pipeline": [{{"$match": {{}}}}, {stage}], "cursor": {{}}}}'

    with pytest.raises(ActionFailure, match=r"\$out or \$merge"):
        run_command(_params(command), soar, asset)

    assert commands == []


@pytest.mark.parametrize(
    "pipeline",
    [
        # Extended JSON turns a stage with $ref and $id into a DBRef, not a dict
        '[{"$out": "copy", "$ref": "a", "$id": 1}]',
        '{"0": {"$out": "copy"}}',
        '[["$out", "copy"]]',
        '"$out"',
    ],
)
def test_an_aggregate_pipeline_of_another_shape_needs_allow_writes(
    commands, soar, asset, pipeline
) -> None:
    command = f'{{"aggregate": "people", "pipeline": {pipeline}, "cursor": {{}}}}'

    with pytest.raises(ActionFailure, match="must be a list of stage objects"):
        run_command(_params(command), soar, asset)

    assert commands == []


def test_an_aggregate_without_a_pipeline_is_left_to_the_server(
    commands, soar, asset
) -> None:
    run_command(_params('{"aggregate": "people", "cursor": {}}'), soar, asset)

    assert len(commands) == 1


def test_allow_writes_runs_write_commands(commands, soar, asset) -> None:
    run_command(
        _write(
            '{"createIndexes": "people", "indexes": [{"key": {"name": 1}, "name": "name_1"}]}'
        ),
        soar,
        asset,
    )

    assert next(iter(commands[0])) == "createIndexes"


@pytest.mark.parametrize("allow_writes", [True, False])
@pytest.mark.parametrize(
    "command",
    [
        '{"createUser": "x", "pwd": "y", "roles": []}',  # pragma: allowlist secret
        '{"updateUser": "x", "PWD": "y"}',  # pragma: allowlist secret
    ],
)
def test_a_command_with_a_password_is_not_run(
    commands, soar, asset, command, allow_writes
) -> None:
    # SOAR stores the command with the action run, unencrypted
    with pytest.raises(ActionFailure, match=r"A command with a password \(pwd\)"):
        run_command(_params(command, allow_writes=allow_writes), soar, asset)

    assert commands == []


def test_a_refused_password_is_masked_in_the_stored_parameters(
    commands, soar, asset
) -> None:
    command = (
        '{"createUser": "x", "pwd": "s3cret", "roles": []}'  # pragma: allowlist secret
    )

    result = run_command_action(_write(command), soar, asset)

    assert result.get_status() is False
    stored = result.get_param()["command"]
    assert "s3cret" not in stored
    assert json.loads(stored) == {"createUser": "x", "pwd": "*****", "roles": []}
    assert result.get_param()["allow_writes"] is True
    assert commands == []


def test_a_document_field_called_pwd_is_fine(commands, soar, asset) -> None:
    # Only the command's own pwd holds a password; inserted data may use the name
    run_command(
        _write('{"insert": "people", "documents": [{"pwd": 1}]}'),
        soar,
        asset,
    )

    assert len(commands) == 1


def test_allow_writes_runs_an_aggregate_with_out(commands, soar, asset) -> None:
    run_command(
        _write('{"aggregate": "people", "pipeline": [{"$out": "copy"}], "cursor": {}}'),
        soar,
        asset,
    )

    assert len(commands) == 1


@pytest.mark.parametrize("values", [{}, {"allow_writes": None}])
def test_a_blank_allow_writes_is_off_and_stored_as_false(
    commands, soar, asset, values
) -> None:
    params = RunCommandParams(command='{"drop": "people"}', **values)

    result = run_command_action(params, soar, asset)

    assert result.get_status() is False
    assert "Turn on allow writes" in result.get_message()
    assert result.get_param()["allow_writes"] is False
    assert commands == []


def test_none_from_a_playbook_means_the_defaults(commands, soar, asset) -> None:
    # A playbook can pass None for a blank optional parameter
    params = RunCommandParams(
        command='{"drop": "people"}', allow_writes=None, timeout=None
    )

    with pytest.raises(ActionFailure, match="not on the list of read-only commands"):
        run_command(params, soar, asset)

    assert commands == []


@pytest.mark.parametrize("timeout", [0, -5])
def test_timeout_must_be_positive(commands, soar, asset, timeout) -> None:
    with pytest.raises(ActionFailure, match="timeout must be greater than zero"):
        run_command(_params(timeout=timeout), soar, asset)

    assert commands == []


def test_timeout_limits_the_command(mongo, monkeypatch, soar, asset) -> None:
    # pymongo.timeout() sets a limit that every operation inside it reads
    seen: list[float | None] = []

    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        seen.append(_csot.get_timeout())
        return {"ok": 1.0}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)

    run_command(_params(timeout=7), soar, asset)
    # No timeout: no pymongo.timeout() block, so a timeoutMS in the asset's
    # JSON authentication fields still applies
    run_command(_params(), soar, asset)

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
        run_command(_write('{"cuont": 1}'), soar, asset)

    assert mongo.clients[-1].closed


def test_action_sets_message_and_summary(commands, soar, asset) -> None:
    output = run_command_action(_params(), soar, asset)

    assert soar.message == "Ran the count command"
    assert soar.summary.command == "count"
    data = output.model_dump(by_alias=True)
    assert data["command"] == "count"
    assert data["response"]["n"] == 2


def test_failed_action_keeps_its_parameters(commands, soar, asset) -> None:
    # The SDK's own failure result has no parameters, so the results table
    # would show an empty row
    result = run_command_action(_params('{"drop": "people"}'), soar, asset)

    assert result.get_status() is False
    assert "Turn on allow writes" in result.get_message()
    assert result.get_param()["command"] == '{"drop": "people"}'
    assert result.get_param()["allow_writes"] is False
    assert result.get_data() == []


def test_read_only_command_list_is_exactly_the_documented_one() -> None:
    # Adding a command here lets it run without allow writes: it must only read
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
        == RUN_COMMAND_READ_ONLY_COMMANDS
    )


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
        run_command(
            _write('{"insert": "p", "documents": [{"_id": 1}, {"_id": 1}]}'),
            soar,
            asset,
        )


def test_a_failed_write_keeps_the_reply(reply, soar, asset) -> None:
    # Some documents may have been written; playbooks can read n and writeErrors
    reply.update(
        n=1,
        writeErrors=[{"index": 1, "code": 11000, "errmsg": "E11000 duplicate key"}],
        opTime={"ts": {"t": 1797153646, "i": 17}, "t": 748},
        electionId=ObjectId("7fffffff00000000000002ec"),
        **{"$clusterTime": {"clusterTime": 1}},
    )

    result = run_command_action(
        _write('{"insert": "p", "documents": [{"_id": 1}, {"_id": 1}]}'),
        soar,
        asset,
    )

    assert result.get_status() is False
    assert "E11000 duplicate key. 1 document(s) written." in result.get_message()
    [row] = result.get_data()
    assert row["command"] == "insert"
    assert row["response"]["n"] == 1
    assert row["response"]["writeErrors"][0]["code"] == 11000
    assert not {"$clusterTime", "opTime", "electionId"} & row["response"].keys()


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
        run_command(_write('{"insert": "p"}'), soar, asset)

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
        run_command(
            _write('{"insert": "p", "documents": [{}]}'),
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
        run_command(
            _write(
                '{"bulkWrite": 1, "ops": [{"insert": 0, "document": {"_id": 1}}], '
                '"nsInfo": [{"ns": "soar.people"}]}'
            ),
            soar,
            asset,
        )


def test_bulk_write_without_errors_succeeds(reply, soar, asset) -> None:
    reply.update(nErrors=0, nInserted=1, cursor={"id": 0, "ns": "x", "firstBatch": []})

    output = run_command(_write('{"bulkWrite": 1}'), soar, asset)

    assert _reply(output)["nInserted"] == 1


def test_reads_use_the_assets_read_preference(reply, monkeypatch, soar, asset) -> None:
    # mongomock ignores readPreference in the client options, so set it here
    monkeypatch.setattr(
        mongomock.Database,
        "read_preference",
        property(lambda self: SecondaryPreferred()),
    )

    run_command(_params('{"dbStats": 1}'), soar, asset)

    [(_, _, kwargs)] = reply["_calls"]
    assert kwargs["read_preference"] == SecondaryPreferred()


def test_allow_writes_runs_on_the_primary(reply, soar, asset) -> None:
    run_command(_write('{"dbStats": 1}'), soar, asset)

    [(_, _, kwargs)] = reply["_calls"]
    assert "read_preference" not in kwargs


def test_open_cursor_is_closed(reply, soar, asset) -> None:
    reply.update(
        cursor={"id": 123456, "ns": "soar.people.archive", "firstBatch": [{"a": 1}]}
    )

    output = run_command(_params('{"find": "people.archive"}'), soar, asset)

    # Sent with the same read preference as the find, so it reaches that server
    [(_, _, find_kwargs), (name, args, kwargs)] = reply["_calls"]
    assert (name, args, kwargs) == (
        "killCursors",
        ("people.archive",),
        {"cursors": [123456], **find_kwargs},
    )
    assert "read_preference" in kwargs
    # The reply still has the first batch, and the message says there was more
    assert _reply(output)["cursor"]["firstBatch"] == [{"a": 1}]
    # The closed cursor's ID can't fetch more, so it is not handed on
    assert _reply(output)["cursor"]["id"] == 0
    assert soar.message == (
        "Ran the find command. The reply holds only the first batch of results; "
        "more may be available"
    )


def test_a_list_command_with_more_results_says_so(reply, soar, asset) -> None:
    # listCollections and listIndexes fill the first batch unless the command
    # sets cursor.batchSize
    reply.update(cursor={"id": 99, "ns": "soar.$cmd.listCollections", "firstBatch": []})

    run_command(
        _params('{"listCollections": 1, "cursor": {"batchSize": 1}}'), soar, asset
    )

    assert soar.message.endswith(
        "only the first batch of results; more may be available"
    )


def test_exhausted_cursor_is_not_closed_again(reply, soar, asset) -> None:
    reply.update(cursor={"id": 0, "ns": "soar.people", "firstBatch": []})

    run_command(_params('{"find": "people"}'), soar, asset)

    assert len(reply["_calls"]) == 1
    assert soar.message == "Ran the find command"


def test_closing_a_cursor_has_a_short_time_limit(
    mongo, monkeypatch, soar, asset
) -> None:
    # A command that already ran must not wait on an unreachable server
    limits = []

    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        limits.append((command, _csot.get_timeout()))
        return {"ok": 1.0, "cursor": {"id": 7, "ns": "soar.people", "firstBatch": []}}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)

    run_command(_params('{"find": "people"}'), soar, asset)

    assert limits[1] == ("killCursors", RUN_COMMAND_CLOSE_CURSOR_TIMEOUT)


def test_failure_to_close_a_cursor_is_ignored(mongo, monkeypatch, soar, asset) -> None:
    def fake_command(self, command, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if command == "killCursors":
            raise OperationFailure("cursor not found")
        return {"ok": 1.0, "cursor": {"id": 7, "ns": "soar.people", "firstBatch": []}}

    monkeypatch.setattr(mongomock.Database, "command", fake_command)

    output = run_command(_params('{"find": "people"}'), soar, asset)

    assert _reply(output)["ok"] == 1.0
    # Another run's session can't use it either, so it is cleared all the same
    assert _reply(output)["cursor"]["id"] == 0
