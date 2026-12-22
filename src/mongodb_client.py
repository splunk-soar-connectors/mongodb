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
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pymongo
from bson.errors import BSONError
from bson.json_util import dumps as bson_dumps, loads as bson_loads
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError
from soar_sdk.exceptions import ActionFailure

from .asset import Asset

# Errors pymongo raises for a bad request: server errors, BSON encoding errors,
# the checks it runs before sending (for example an update without $ operators,
# or a filter that is not a document), and OverflowError for an integer larger
# than 8 bytes
MONGO_ERRORS = (PyMongoError, BSONError, TypeError, ValueError, OverflowError)

# The login part of a mongodb:// or mongodb+srv:// Host, between :// and @
_HOST_LOGIN = re.compile(r"^\s*mongodb(?:\+srv)?://([^@/?#]*)@", re.IGNORECASE)

_UNENCRYPTED_FIELD_MESSAGE = (
    "{field} is not stored encrypted, so it can't hold a password. Put the "
    "password in the Password field instead."
)


def _auth_fields(asset: Asset) -> dict[str, Any]:
    """Read the asset's "JSON String for Other Authentication Fields".

    Its keys are passed to pymongo.MongoClient as options, as legacy did, for
    example {"authSource": "admin", "tls": true}.
    """
    if not asset.auth_fields:
        return {}
    try:
        fields = json.loads(asset.auth_fields)
    except ValueError as e:
        raise ActionFailure(
            f"Unable to parse JSON String for Other Authentication Fields: {e}"
        ) from e
    if not isinstance(fields, dict):
        raise ActionFailure(
            "JSON String for Other Authentication Fields must be a JSON object, "
            'for example {"authSource": "admin"}'
        )
    # pymongo reads option names in any letter case
    if any(str(key).lower() == "password" for key in fields):
        raise ActionFailure(
            _UNENCRYPTED_FIELD_MESSAGE.format(
                field="JSON String for Other Authentication Fields"
            )
        )
    return fields


def _check_host_has_no_password(host: str) -> None:
    """Fail when a mongodb:// Host has a password after the user name and a colon.

    Host is a plain asset field, so a password in it would be stored and shown
    unencrypted. A username alone is fine and is used.
    """
    login = _HOST_LOGIN.match(host or "")
    if login and login.group(1).partition(":")[2]:
        raise ActionFailure(_UNENCRYPTED_FIELD_MESSAGE.format(field="Host"))


def create_client(asset: Asset) -> pymongo.MongoClient:
    """Create a MongoDB client for the asset. It connects on first use."""
    _check_host_has_no_password(asset.host)
    options = _auth_fields(asset)
    # Only pass a login the asset has. Legacy always passed username= and password=,
    # so their None replaced a username written in the Host connection string
    if asset.username:
        options["username"] = asset.username
    if asset.password:
        options["password"] = asset.password
    try:
        return pymongo.MongoClient(asset.host, **options)
    except MONGO_ERRORS as e:
        raise ActionFailure(f"Unable to create the MongoDB client: {e}") from e


@contextmanager
def open_database(asset: Asset) -> Iterator[Database]:
    """Give the asset's database, and close the connection afterwards.

    The client is available as `database.client`.
    """
    client = create_client(asset)
    try:
        try:
            database = client[asset.database]
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Invalid database name: {e}") from e
        yield database
    finally:
        client.close()


def get_collection(database: Database, name: str) -> Collection:
    try:
        return database[name]
    except MONGO_ERRORS as e:
        raise ActionFailure(f"Invalid collection name: {e}") from e


def get_existing_collection(database: Database, name: str) -> Collection:
    """Like get_collection, but fail if the collection does not exist.

    MongoDB accepts reads and writes on a collection that does not exist. Legacy
    failed get, update and delete data in that case, so a typo in the name is
    reported instead of matching nothing.
    """
    try:
        names = database.list_collection_names()
    except MONGO_ERRORS as e:
        raise ActionFailure(f"Error listing collections: {e}") from e
    if name not in names:
        raise ActionFailure("Specified collection does not exist")
    return get_collection(database, name)


def load_bson(text: str, what: str) -> Any:
    """Parse a parameter written as MongoDB Extended JSON.

    Plain JSON works, and so do BSON types such as {"$oid": "..."} for an ObjectId,
    the same as legacy.
    """
    try:
        return bson_loads(text)
    # KeyError: a type missing a part, e.g. {"$binary": {"base64": "AA=="}}.
    # ArithmeticError: e.g. {"$numberDecimal": "x"} (decimal.InvalidOperation).
    # RecursionError: JSON nested too deeply to parse
    except (
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
        RecursionError,
        BSONError,
    ) as e:
        raise ActionFailure(f"Unable to load {what}: {e}") from e


def to_json(value: Any) -> Any:
    """Turn BSON values into MongoDB Extended JSON, as legacy stored them.

    For example an ObjectId becomes {"$oid": "..."}, which can be pasted straight
    into another action's filter.
    """
    return json.loads(bson_dumps(value))
