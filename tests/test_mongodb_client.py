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
"""Checks the shared MongoDB helpers: client options, parsing and errors."""

import datetime
from functools import partial

import pymongo
import pytest
from bson import ObjectId
from soar_sdk.exceptions import ActionFailure

from src import mongodb_client
from src.mongodb_client import (
    create_client,
    get_existing_collection,
    load_bson,
    open_database,
    to_json,
)

from .conftest import (
    COLLECTION,
    DATABASE,
    FAKE_PASSWORD,
    FAKE_USERNAME,
    HOST,
    make_asset,
)


def test_client_gets_the_host_and_login(mongo) -> None:
    create_client(make_asset())

    assert mongo.created == [
        (HOST, {"username": FAKE_USERNAME, "password": FAKE_PASSWORD})
    ]


@pytest.mark.parametrize("blank", [None, ""])
def test_blank_login_fields_are_not_passed(mongo, blank) -> None:
    create_client(make_asset(username=blank, password=blank))

    assert mongo.options == {}


def test_other_authentication_fields_are_passed_as_client_options(mongo) -> None:
    create_client(make_asset(auth_fields='{"authSource": "admin", "tls": true}'))

    assert mongo.options == {
        "authSource": "admin",
        "tls": True,
        "username": FAKE_USERNAME,
        "password": FAKE_PASSWORD,
    }


def test_login_fields_win_over_the_same_keys_in_other_authentication_fields(
    mongo,
) -> None:
    create_client(make_asset(auth_fields='{"username": "other"}'))

    assert mongo.options["username"] == FAKE_USERNAME


@pytest.mark.parametrize(
    "auth_fields, message",
    [
        (
            "{authSource: admin}",
            "Unable to parse JSON String for Other Authentication Fields",
        ),
        (
            '["authSource"]',
            "JSON String for Other Authentication Fields must be a JSON object",
        ),
    ],
)
def test_bad_other_authentication_fields_fail(mongo, auth_fields, message) -> None:
    with pytest.raises(ActionFailure) as error:
        create_client(make_asset(auth_fields=auth_fields))

    assert error.value.message.startswith(message)
    assert mongo.created == []


def _real_client_login(monkeypatch, asset) -> tuple[str, str] | None:
    """The login real pymongo would use, without connecting anywhere."""
    monkeypatch.setattr(
        mongodb_client.pymongo,
        "MongoClient",
        partial(pymongo.MongoClient, connect=False),
    )
    client = create_client(asset)
    try:
        credentials = client.options.pool_options._credentials
        return (
            None if credentials is None else (credentials.username, credentials.source)
        )
    finally:
        client.close()


@pytest.mark.parametrize(
    "host",
    [
        "mongodb://uriuser:uripass@mongo.example:27017",  # pragma: allowlist secret
        "mongodb+srv://uriuser:uripass@cluster0.example.net/?retryWrites=true",  # pragma: allowlist secret
        "  MONGODB://uriuser:uripass@mongo.example",  # pragma: allowlist secret
    ],
)
def test_a_password_in_the_host_is_refused(mongo, host) -> None:
    # Host is a plain asset field, so a password in it would not be encrypted
    with pytest.raises(ActionFailure) as error:
        create_client(make_asset(host=host, username=None, password=None))

    assert error.value.message == (
        "Host is not stored encrypted, so it can't hold a password. Put the "
        "password in the Password field instead."
    )
    assert mongo.created == []


@pytest.mark.parametrize("key", ["password", "Password"])
def test_a_password_in_other_authentication_fields_is_refused(mongo, key) -> None:
    # pymongo reads option names in any letter case
    with pytest.raises(ActionFailure) as error:
        create_client(make_asset(auth_fields=f'{{"{key}": "x"}}'))

    assert error.value.message.startswith(
        "JSON String for Other Authentication Fields is not stored encrypted"
    )
    assert mongo.created == []


def test_a_username_in_the_host_is_used_with_the_password_field(monkeypatch) -> None:
    # Legacy passed username=None, which made pymongo drop the username in the URI
    asset = make_asset(
        host="mongodb://uriuser@mongo.example:27017/?authSource=admin",
        username=None,
    )

    assert _real_client_login(monkeypatch, asset) == ("uriuser", "admin")


def test_login_fields_win_over_a_username_in_the_host(monkeypatch) -> None:
    asset = make_asset(host="mongodb://uriuser@mongo.example:27017")

    assert _real_client_login(monkeypatch, asset) == (FAKE_USERNAME, "admin")


@pytest.mark.parametrize(
    "host",
    [
        "mongo.example:27017",
        "mongodb://mongo.example:27017/?authSource=admin",
        "mongodb://uriuser:@mongo.example:27017",
        "mongodb://mongo.example:27017/?appName=a:b@c",
    ],
)
def test_a_host_without_a_password_is_accepted(mongo, host) -> None:
    create_client(make_asset(host=host))

    assert len(mongo.created) == 1


def test_invalid_host_uri_fails_with_a_readable_error() -> None:
    # Real pymongo: it checks the URI when the client is created
    with pytest.raises(ActionFailure) as error:
        create_client(make_asset(host="mongodb://"))

    assert error.value.message.startswith("Unable to create the MongoDB client: ")


def test_open_database_gives_the_asset_database_and_closes_the_client(mongo) -> None:
    with open_database(make_asset()) as database:
        assert database.name == DATABASE

    assert mongo.clients[0].closed is True


def test_open_database_closes_the_client_when_the_action_fails(mongo) -> None:
    with pytest.raises(ActionFailure), open_database(make_asset()):
        raise ActionFailure("boom")

    assert mongo.clients[0].closed is True


def test_invalid_database_name_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        mongodb_client.pymongo,
        "MongoClient",
        partial(pymongo.MongoClient, connect=False),
    )

    with pytest.raises(ActionFailure) as error, open_database(make_asset(database="")):
        pass

    assert error.value.message.startswith("Invalid database name: ")


def test_load_bson_reads_extended_json() -> None:
    value = load_bson('{"_id": {"$oid": "5a345b47f059c578423564b4"}, "n": 1}', "filter")

    assert value == {"_id": ObjectId("5a345b47f059c578423564b4"), "n": 1}


@pytest.mark.parametrize(
    "text",
    [
        '{"_id": badbsonjson}',
        '{"_id": {"$oid": "not-an-object-id"}}',
        "",
        # bson raises KeyError for a type with a part missing
        '{"a": {"$binary": {"base64": "AA=="}}}',
        # and decimal.InvalidOperation for a bad decimal
        '{"a": {"$numberDecimal": "x"}}',
        # json raises RecursionError for very deep nesting
        pytest.param("[" * 100_000, id="nested too deeply"),
    ],
)
def test_load_bson_fails_with_the_parameter_name(text) -> None:
    with pytest.raises(ActionFailure) as error:
        load_bson(text, "filter")

    assert error.value.message.startswith("Unable to load filter: ")


def test_to_json_writes_bson_types_as_extended_json() -> None:
    value = to_json(
        {
            "_id": ObjectId("5a345b47f059c578423564b4"),
            "when": datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC),
        }
    )

    assert value == {
        "_id": {"$oid": "5a345b47f059c578423564b4"},
        "when": {"$date": "2026-12-01T00:00:00Z"},
    }


def test_existing_collection_is_returned(mongo, collection) -> None:
    with open_database(make_asset()) as database:
        assert get_existing_collection(database, COLLECTION).name == COLLECTION


def test_missing_collection_fails_like_legacy(mongo, collection) -> None:
    with pytest.raises(ActionFailure) as error, open_database(make_asset()) as database:
        get_existing_collection(database, "nonexistent")

    assert error.value.message == "Specified collection does not exist"
