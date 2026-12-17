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

"""The run command action: run a MongoDB database command.

The command is one Extended JSON object, written as for db.runCommand(): its
first key is the command name. Only read-only commands run unless allow writes
is on.
"""

import json
import re
from contextlib import nullcontext, suppress
from typing import Any

import pymongo
from pydantic import ConfigDict, field_validator
from pymongo.database import Database
from soar_sdk.abstract import SOARClient
from soar_sdk.action_results import ActionOutput, OutputField
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import Param, Params

from ..asset import Asset
from ..consts import (
    RUN_COMMAND_CLOSE_CURSOR_TIMEOUT,
    RUN_COMMAND_INTERNAL_REPLY_FIELDS,
    RUN_COMMAND_READ_ONLY_COMMANDS,
    RUN_COMMAND_WRITE_STAGES,
)
from ..mongodb_client import MONGO_ERRORS, load_bson, open_database, to_json
from ..results import failed_result

# A MongoDB command name, such as "count" or "dbStats"
_COMMAND_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class RunCommandParams(Params):
    command: str = Param(
        description=(
            "The database command, as a MongoDB Extended JSON object whose first key "
            'is the command name, for example {"count": "mycollection", "query": '
            '{"status": "open"}}, {"dbStats": 1} or {"aggregate": "mycollection", '
            '"pipeline": [...], "cursor": {}}.'
        ),
        required=True,
    )
    allow_writes: bool = Param(
        description=(
            "Run any command the asset's MongoDB user is allowed to run, including "
            "ones that change data or settings, such as insert, update, delete, drop "
            "or createIndexes. When off, only these read-only commands run: "
            "find, aggregate without $out or $merge, count, distinct, "
            "listCollections, listIndexes, dbStats, collStats, ping, buildInfo, "
            "hello, connectionStatus and serverStatus."
        ),
        required=False,
        default=False,
    )
    timeout: int | None = Param(
        description="Time limit for the command, in seconds. Leave blank to use the asset's settings.",
        required=False,
    )

    # A playbook can pass None for a blank checkbox; it means off
    @field_validator("allow_writes", mode="before")
    @classmethod
    def _none_is_off(cls, value: Any) -> Any:
        return False if value is None else value


class CommandReplyOutput(ActionOutput):
    """The server's reply, as MongoDB Extended JSON.

    Each command replies with its own fields (n, cursor, values, ...), so every
    field is kept; only ok, which every reply has, is declared.
    """

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    ok: float | None = OutputField(example_values=[1.0])


class RunCommandOutput(ActionOutput):
    command: str | None = OutputField(example_values=["count", "find", "dbStats"])
    response: CommandReplyOutput | None = None


class RunCommandSummary(ActionOutput):
    command: str | None = OutputField(example_values=["count"])


class PasswordCommandFailure(ActionFailure):
    """A command with a password. Keeps the command with the password masked."""

    def __init__(self, message: str, masked_command: str) -> None:
        super().__init__(message)
        self.masked_command = masked_command


def parse_command(text: str) -> dict[str, Any]:
    """Return the command document; MongoDB reads its first key as the command."""
    command = load_bson(text, "command")
    if not isinstance(command, dict) or not command:
        raise ActionFailure(
            'command must be a JSON object whose first key is the command name, for example {"count": "mycollection"}'
        )
    name = next(iter(command))
    if not _COMMAND_NAME.match(name):
        raise ActionFailure(
            f"Invalid command name: '{name}'. The first key of command must be a "
            "MongoDB command name such as 'count' or 'dbStats'."
        )
    # createUser and updateUser take the password in pwd. SOAR stores the command
    # with the action run, unencrypted, so a command with a password isn't run
    if any(str(key).lower() == "pwd" for key in command):
        masked = {
            key: "*****" if str(key).lower() == "pwd" else value
            for key, value in command.items()
        }
        raise PasswordCommandFailure(
            "A command with a password (pwd) can't be run: SOAR stores the command "
            "with the action run, unencrypted. Create or change MongoDB users "
            "outside SOAR.",
            json.dumps(to_json(masked)),
        )
    return command


def check_read_only(command: dict[str, Any]) -> None:
    """Fail unless the command only reads, when allow writes is off."""
    name = next(iter(command))
    if name.lower() not in RUN_COMMAND_READ_ONLY_COMMANDS:
        raise ActionFailure(
            f"'{name}' is not on the list of read-only commands. Turn on allow "
            "writes to run it."
        )
    if name.lower() != "aggregate" or "pipeline" not in command:
        return

    # aggregate is read-only unless a stage writes the results to a collection.
    # Only a list of plain stage objects is checked and run: any other shape (for
    # example a stage that Extended JSON turns into a DBRef) could hide a stage
    pipeline = command["pipeline"]
    if not isinstance(pipeline, list) or any(
        type(stage) is not dict for stage in pipeline
    ):
        raise ActionFailure(
            "The aggregate pipeline must be a list of stage objects, such as "
            '[{"$match": {...}}]. Turn on allow writes to run any other pipeline.'
        )
    if any(RUN_COMMAND_WRITE_STAGES & set(stage) for stage in pipeline):
        raise ActionFailure(
            "An aggregate with $out or $merge writes data. Turn on allow writes to "
            "run it."
        )


class WriteErrorFailure(ActionFailure):
    """A write the server answered with errors. Keeps the reply for the result."""

    def __init__(self, message: str, output: "RunCommandOutput") -> None:
        super().__init__(message)
        self.output = output


def _check_write_errors(name: str, reply: dict[str, Any]) -> None:
    """Fail when a write command was only partly or not at all applied.

    MongoDB answers ok: 1 for insert, update, delete and findAndModify even when
    documents were rejected (for example a duplicate _id), and puts the reasons
    in writeErrors or writeConcernError; pymongo does not raise for them.

    The message has the server's reason and, when the reply counts them, how
    many documents were written, but not the whole reply: it also holds cluster
    times and signatures that only make the message hard to read.
    """
    written = f" {reply['n']} document(s) written." if "n" in reply else ""
    errors = reply.get("writeErrors") or []
    if errors:
        first = errors[0].get("errmsg", "unknown error")
        more = f" (and {len(errors) - 1} more)" if len(errors) > 1 else ""
        raise ActionFailure(
            f"Error running the {name} command: {first}{more}.{written}"
        )
    # bulkWrite (MongoDB 8.0+) counts its failed operations in nErrors and
    # reports each one as an ok: 0 entry in its cursor instead
    failed = reply.get("nErrors")
    if failed:
        cursor = reply.get("cursor")
        batch = cursor.get("firstBatch") if isinstance(cursor, dict) else None
        first = next(
            (
                str(entry.get("errmsg", "unknown error"))
                for entry in batch or []
                if isinstance(entry, dict) and not entry.get("ok")
            ),
            "unknown error",
        )
        raise ActionFailure(
            f"Error running the {name} command: {failed} operation(s) failed, "
            f"the first with: {first}."
        )
    concern = reply.get("writeConcernError")
    if concern:
        raise ActionFailure(
            f"Error running the {name} command: write concern error: "
            f"{concern.get('errmsg', 'unknown error')}.{written}"
        )


def _close_cursor(
    database: Database, reply: dict[str, Any], options: dict[str, Any]
) -> bool:
    """Close the server cursor a command leaves open, and say if there was one.

    An open cursor means more results than the first batch: find and aggregate
    return 101 documents in it by default, and listCollections and listIndexes
    fill it unless the command sets cursor.batchSize. Only the first batch is
    returned, so the rest of the results are not needed.
    Best effort: it is sent with the command's read preference and a short time
    limit, so an unreachable server can't hold up a command that already ran.
    With a primary read preference it reaches the server that holds the cursor;
    with a secondary or nearest one pymongo may pick another member, which
    reports the cursor as not found. The cursor belongs to this run's session,
    so the server closes it once that session ends or expires (by default after
    30 minutes idle).
    """
    cursor = reply.get("cursor")
    if not isinstance(cursor, dict) or not cursor.get("id"):
        return False
    collection = str(cursor.get("ns", "")).partition(".")[2]
    if collection:
        with (
            suppress(*MONGO_ERRORS),
            pymongo.timeout(RUN_COMMAND_CLOSE_CURSOR_TIMEOUT),
        ):
            database.command(
                "killCursors", collection, cursors=[cursor["id"]], **options
            )
    return True


def run_command(
    params: RunCommandParams, soar: SOARClient, asset: Asset
) -> RunCommandOutput:
    """Run the command and return the server's reply as Extended JSON."""
    command = parse_command(params.command)
    name = next(iter(command))
    if not params.allow_writes:
        check_read_only(command)
    if params.timeout is not None and params.timeout <= 0:
        raise ActionFailure("timeout must be greater than zero")

    with open_database(asset) as database:
        # Database.command reads from the primary unless told otherwise. Reads
        # follow the asset's read preference, as get data does; a command that
        # may write must go to the primary.
        options: dict[str, Any] = {}
        if not params.allow_writes:
            options["read_preference"] = database.read_preference
        # Only set a limit when one is given: pymongo.timeout(None) would also
        # remove a timeoutMS set in the asset's JSON authentication fields
        limit = pymongo.timeout(params.timeout) if params.timeout else nullcontext()
        try:
            with limit:
                reply = database.command(command, **options)
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error running the {name} command: {e}") from e
        more_results = _close_cursor(database, reply, options)
    if more_results:
        # The cursor was closed (or, if the close missed, is still owned by
        # this run's session), so no playbook can fetch more with its ID.
        # 0 is MongoDB's "no more results"; the message says there were more.
        reply["cursor"]["id"] = 0

    for field in RUN_COMMAND_INTERNAL_REPLY_FIELDS:
        reply.pop(field, None)
    output = RunCommandOutput(
        command=name, response=CommandReplyOutput(**to_json(reply))
    )

    try:
        _check_write_errors(name, reply)
    except ActionFailure as e:
        # Keep the reply, so a playbook can read n and writeErrors
        raise WriteErrorFailure(e.message, output) from None

    message = f"Ran the {name} command"
    if more_results:
        message += (
            ". The reply holds only the first batch of results; more may be available"
        )
    soar.set_message(message)
    soar.set_summary(RunCommandSummary(command=name))
    return output


def run_command_action(params: RunCommandParams, soar: SOARClient, asset: Asset):
    """Run a MongoDB database command on the asset's database"""
    # Registered as "run command" (see register_actions). No return
    # annotation on purpose: the output schema comes from output_class.
    try:
        return run_command(params, soar, asset)
    except ActionFailure as e:
        # Keep the parameters on a failed run too, as the other actions do,
        # and the reply of a write the server answered with errors
        data = (
            e.output.model_dump(by_alias=True)
            if isinstance(e, WriteErrorFailure)
            else None
        )
        if isinstance(e, PasswordCommandFailure):
            # Don't store the password in the result's parameters either
            params = params.model_copy(update={"command": e.masked_command})
        return failed_result("run command", params, e, data=data)
