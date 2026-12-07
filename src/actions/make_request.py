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

"""The make request action: run a MongoDB database command.

MongoDB has no HTTP API, so the SDK's make request fields are mapped onto a
database command, the way the AD LDAP app maps them onto an LDAP search:
endpoint is the command name, body is the rest of the command, GET runs only
read-only commands and POST runs any command.
"""

import re
from contextlib import nullcontext, suppress
from typing import Any

import pymongo
from bson.json_util import dumps as bson_dumps
from pymongo.database import Database
from soar_sdk.abstract import SOARClient
from soar_sdk.action_results import ActionResult, MakeRequestOutput
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import MakeRequestParams, Param

from ..asset import Asset
from ..consts import (
    MAKE_REQUEST_CLOSE_CURSOR_TIMEOUT,
    MAKE_REQUEST_METHODS,
    MAKE_REQUEST_READ_ONLY_COMMANDS,
    MAKE_REQUEST_STATUS_CODE,
    MAKE_REQUEST_WRITE_STAGES,
)
from ..mongodb_client import MONGO_ERRORS, load_bson, open_database
from ..results import failed_result

# A MongoDB command name, such as "count" or "dbStats"
_COMMAND_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class MongoMakeRequestParams(MakeRequestParams):
    http_method: str = Param(
        description=(
            "GET runs a read-only command (find, aggregate without $out or $merge, "
            "count, distinct, listCollections, listIndexes, dbStats, collStats, ping, "
            "buildInfo, hello, connectionStatus, serverStatus). POST runs any command "
            "the asset's MongoDB user is allowed to run."
        ),
        required=True,
        value_list=list(MAKE_REQUEST_METHODS),
    )
    endpoint: str = Param(
        description=(
            "MongoDB database command to run on the asset's database, for example "
            "'count', 'find', 'aggregate', 'distinct' or 'dbStats'."
        ),
        required=True,
    )
    body: str = Param(
        description=(
            "The rest of the command, as a MongoDB Extended JSON object, for example "
            '{"count": "mycollection", "query": {"status": "open"}} or '
            '{"aggregate": "mycollection", "pipeline": [...], "cursor": {}} '
            "(aggregate needs cursor). The command's own value (here "
            '"mycollection") defaults to 1 when left out.'
        ),
        required=False,
    )
    headers: str = Param(
        description="Not used for MongoDB commands. Setting it fails the action.",
        required=False,
    )
    query_parameters: str = Param(
        description="Not used for MongoDB commands. Setting it fails the action.",
        required=False,
    )
    timeout: int = Param(
        description="Time limit for the command, in seconds. Leave blank to use the asset's settings.",
        required=False,
    )
    verify_ssl: bool = Param(
        description=(
            "Not used for MongoDB commands. TLS is set on the asset, in the Host or "
            "in the JSON String for Other Authentication Fields."
        ),
        required=False,
        default=True,
    )


def _check_unused_fields(params: MongoMakeRequestParams) -> None:
    for name in ("headers", "query_parameters"):
        if (getattr(params, name) or "").strip():
            raise ActionFailure(
                f"{name} is not used for MongoDB commands; leave it blank"
            )


def _get_method(params: MongoMakeRequestParams) -> str:
    method = params.http_method.strip().upper()
    if method not in MAKE_REQUEST_METHODS:
        raise ActionFailure(
            f"Unsupported method '{params.http_method}'. Use GET for a read-only "
            "command or POST for any command."
        )
    return method


def _get_command_name(params: MongoMakeRequestParams) -> str:
    name = params.endpoint.strip()
    if not _COMMAND_NAME.match(name):
        raise ActionFailure(
            f"Invalid endpoint: '{params.endpoint}'. Give a MongoDB command name such "
            "as 'count' or 'dbStats', and put the rest of the command in body."
        )
    return name


def build_command(name: str, body: str | None) -> dict[str, Any]:
    """Return the command document, with the command name as its first key.

    MongoDB reads the first key as the command, so the name always comes from
    endpoint. If body also has the name (in any case), its value is used;
    otherwise the value is 1, as for {"dbStats": 1}.
    """
    fields: dict[str, Any] = {}
    if body and body.strip():
        fields = load_bson(body, "body")
        if not isinstance(fields, dict):
            raise ActionFailure(
                'body must be a JSON object, for example {"count": "mycollection"}'
            )

    value: Any = 1
    for key in list(fields):
        if key.lower() == name.lower():
            value = fields.pop(key)
    return {name: value, **fields}


def check_read_only(command: dict[str, Any]) -> None:
    """Fail unless the command only reads, for GET requests."""
    name = next(iter(command))
    if name.lower() not in MAKE_REQUEST_READ_ONLY_COMMANDS:
        raise ActionFailure(
            f"'{name}' is not a read-only command, so it can't be run with GET. "
            "Use POST to run it."
        )

    # aggregate is read-only unless a stage writes the results to a collection
    pipeline = command.get("pipeline")
    if name.lower() == "aggregate" and isinstance(pipeline, list):
        for stage in pipeline:
            if isinstance(stage, dict) and MAKE_REQUEST_WRITE_STAGES & set(stage):
                raise ActionFailure(
                    "An aggregate with $out or $merge writes data, so it can't be "
                    "run with GET. Use POST to run it."
                )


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
) -> None:
    """Close the server cursor a find or aggregate leaves open.

    Only the first batch is returned, so the rest of the results are not needed.
    Best effort: it is sent with the command's read preference, so it usually
    reaches the server that holds the cursor, and it gets a short time limit so
    an unreachable server can't hold up a command that already ran. The server
    closes any cursor it misses after 10 minutes idle.
    """
    cursor = reply.get("cursor")
    if not isinstance(cursor, dict) or not cursor.get("id"):
        return
    collection = str(cursor.get("ns", "")).partition(".")[2]
    if not collection:
        return
    with suppress(MONGO_ERRORS), pymongo.timeout(MAKE_REQUEST_CLOSE_CURSOR_TIMEOUT):
        database.command("killCursors", collection, cursors=[cursor["id"]], **options)


def make_request(
    params: MongoMakeRequestParams, soar: SOARClient, asset: Asset
) -> MakeRequestOutput:
    """Run the command and return the server's reply as Extended JSON."""
    _check_unused_fields(params)
    method = _get_method(params)
    name = _get_command_name(params)
    command = build_command(name, params.body)
    if method == "GET":
        check_read_only(command)
    if params.timeout is not None and params.timeout <= 0:
        raise ActionFailure("timeout must be greater than zero")

    with open_database(asset) as database:
        # Database.command reads from the primary unless told otherwise. Reads
        # follow the asset's read preference, as get data does; writes must go
        # to the primary.
        options: dict[str, Any] = {}
        if method == "GET":
            options["read_preference"] = database.read_preference
        # Only set a limit when one is given: pymongo.timeout(None) would also
        # remove a timeoutMS set in the asset's JSON authentication fields
        limit = pymongo.timeout(params.timeout) if params.timeout else nullcontext()
        try:
            with limit:
                reply = database.command(command, **options)
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error running the {name} command: {e}") from e
        _close_cursor(database, reply, options)

    _check_write_errors(name, reply)

    # The command ran; MongoDB has no status code, so report 200 like a
    # successful HTTP request. A failed command fails the action instead.
    return MakeRequestOutput(
        status_code=MAKE_REQUEST_STATUS_CODE, response_body=bson_dumps(reply)
    )


def make_request_action(params: MongoMakeRequestParams, soar: SOARClient, asset: Asset):
    """
    Run a MongoDB database command on the asset's database. GET runs read-only commands; POST runs any command.
    """
    # SDK 8.0.2's make_request decorator ignores soar.set_summary() and
    # soar.set_message(), so build the ActionResult here (as the IPinfo app does).
    # No return annotation on purpose: the decorator reads the output schema
    # from output_class=MakeRequestOutput instead (see register_actions).
    try:
        output = make_request(params, soar, asset)
    except ActionFailure as e:
        # Keep the parameters on a failed run too, as the other actions do
        return failed_result("make request", params, e)

    result = ActionResult(
        status=True,
        message=f"Ran the {params.endpoint.strip()} command",
        param=params.model_dump(),
    )
    result.add_data(output.model_dump(by_alias=True))
    result.set_summary({"status_code": output.status_code})
    return result
