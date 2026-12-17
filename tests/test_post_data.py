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
"""Checks post data against an in-memory MongoDB."""

import mongomock
import pytest
from bson import ObjectId
from pymongo.errors import BulkWriteError, WriteError
from pymongo.results import InsertManyResult, InsertOneResult
from soar_sdk.action_results import ActionResult
from soar_sdk.exceptions import ActionFailure

from src.actions.post_data import (
    PostDataOutput,
    PostDataParams,
    post_data,
    post_data_action,
)

from .conftest import COLLECTION, raise_error

OID = ObjectId("5a345b47f059c578423564b4")


def _params(data: str, collection: str = COLLECTION) -> PostDataParams:
    return PostDataParams(collection=collection, data=data)


def test_post_one_document(mongo, soar, asset) -> None:
    rows = post_data(_params('{"key1": "value1", "key2": {"sub": 1}}'), soar, asset)

    [stored] = list(mongo.database()[COLLECTION].find())
    assert stored["key1"] == "value1"
    assert stored["key2"] == {"sub": 1}
    # The new ObjectId, in the form a later filter can use
    [row] = [r.model_dump(by_alias=True) for r in rows]
    # Only the new ID: the action status stays in action_result.status
    assert row == {"_id": {"$oid": str(stored["_id"])}}
    assert soar.message == "Successfully added to database"


def test_post_a_list_adds_every_document(mongo, soar, asset) -> None:
    rows = post_data(_params('[{"a": 1}, {"a": 2}]'), soar, asset)

    stored = list(mongo.database()[COLLECTION].find())
    assert [d["a"] for d in stored] == [1, 2]
    assert [r.model_dump(by_alias=True)["_id"] for r in rows] == [
        {"$oid": str(d["_id"])} for d in stored
    ]


def test_post_keeps_an_id_given_in_the_data(mongo, soar, asset) -> None:
    rows = post_data(_params('{"_id": 1, "a": "b"}'), soar, asset)

    assert rows[0].model_dump(by_alias=True)["_id"] == 1
    assert mongo.database()[COLLECTION].find_one({"_id": 1}) == {"_id": 1, "a": "b"}


def test_post_reads_extended_json(mongo, soar, asset) -> None:
    post_data(_params('{"_id": {"$oid": "5a345b47f059c578423564b4"}}'), soar, asset)

    assert mongo.database()[COLLECTION].find_one()["_id"] == ObjectId(
        "5a345b47f059c578423564b4"  # pragma: allowlist secret
    )


def test_post_creates_a_new_collection(mongo, soar, asset) -> None:
    # Unlike the other actions, post data does not need an existing collection
    post_data(_params('{"a": 1}', collection="brand_new"), soar, asset)

    assert "brand_new" in mongo.database().list_collection_names()


@pytest.mark.parametrize(
    "data, message",
    [
        ('{"a": not json}', "Unable to load data: "),
        ('"just text"', "Unable to post data, must be either dict or list"),
        ("5", "Unable to post data, must be either dict or list"),
        ("[]", "Unable to add to database: "),
        ("[1, 2]", "Unable to add to database: "),
    ],
)
def test_bad_data_fails(mongo, soar, asset, data, message) -> None:
    with pytest.raises(ActionFailure) as error:
        post_data(_params(data), soar, asset)

    assert error.value.message.startswith(message)
    assert soar.message is None


def test_invalid_collection_name_fails(mongo, soar, asset) -> None:
    with pytest.raises(ActionFailure) as error:
        post_data(_params('{"a": 1}', collection="bad$name"), soar, asset)

    assert error.value.message.startswith("Invalid collection name: ")


def test_server_rejecting_the_document_fails(mongo, soar, asset, monkeypatch) -> None:
    # The app tests post {"$invalidkeyname": ...}; MongoDB rejects it on the server
    monkeypatch.setattr(
        mongomock.Collection,
        "insert_one",
        raise_error(WriteError("Document can't have $ prefixed field names")),
    )

    with pytest.raises(ActionFailure) as error:
        post_data(_params('{"$invalidkeyname": "x"}'), soar, asset)

    assert error.value.message == (
        "Unable to add to database: Document can't have $ prefixed field names"
    )


def test_an_integer_over_8_bytes_fails(mongo, soar, asset, monkeypatch) -> None:
    # pymongo raises OverflowError when it encodes the document
    monkeypatch.setattr(
        mongomock.Collection,
        "insert_one",
        raise_error(OverflowError("MongoDB can only handle up to 8-byte ints")),
    )

    with pytest.raises(ActionFailure) as error:
        post_data(_params('{"a": 100000000000000000000000}'), soar, asset)

    assert error.value.message == (
        "Unable to add to database: MongoDB can only handle up to 8-byte ints"
    )


def test_a_partial_insert_says_which_document_failed_and_how_many_were_written(
    mongo, soar, asset
) -> None:
    mongo.database()[COLLECTION].insert_one({"_id": 2})

    with pytest.raises(ActionFailure) as error:
        post_data(_params('[{"_id": 1}, {"_id": 2}, {"_id": 3}]'), soar, asset)

    # MongoDB inserts in order and stops at the first error; _id 1 stays written
    assert error.value.message.startswith(
        "Unable to add to database: document 1 failed: E11000"
    )
    assert error.value.message.endswith(". 1 document(s) written.")
    assert [d["_id"] for d in mongo.database()[COLLECTION].find()] == [2, 1]


def test_a_partial_insert_stores_a_row_for_each_document_written(
    mongo, soar, asset
) -> None:
    mongo.database()[COLLECTION].insert_one({"_id": 2})

    result = post_data_action(
        _params('[{"_id": 1}, {"_id": 2}, {"_id": 3}]'), soar, asset
    )

    assert result.get_status() is False
    assert result.get_message().endswith(". 1 document(s) written.")
    assert result.get_data() == [{"_id": 1}]


def test_a_partial_insert_stores_the_ids_mongodb_added(
    mongo, soar, asset, monkeypatch
) -> None:
    # pymongo gives each document an ObjectId _id before sending it
    def insert_many(self, documents, *args, **kwargs):
        for document in documents:
            document["_id"] = OID
        raise BulkWriteError({"writeErrors": [{"index": 1}], "nInserted": 1})

    monkeypatch.setattr(mongomock.Collection, "insert_many", insert_many)

    result = post_data_action(_params('[{"a": 1}, {"a": 2}]'), soar, asset)

    assert result.get_data() == [{"_id": {"$oid": str(OID)}}]


def test_a_write_concern_error_is_reported(mongo, soar, asset, monkeypatch) -> None:
    details = {
        "writeErrors": [],
        "writeConcernErrors": [{"errmsg": "waiting for replication timed out"}],
        "nInserted": 2,
    }
    monkeypatch.setattr(
        mongomock.Collection, "insert_many", raise_error(BulkWriteError(details))
    )

    with pytest.raises(ActionFailure) as error:
        post_data(_params('[{"a": 1}, {"a": 2}]'), soar, asset)

    assert error.value.message == (
        "Unable to add to database: write concern error: waiting for replication "
        "timed out. 2 document(s) written."
    )


@pytest.mark.parametrize(
    "method, data, result",
    [
        ("insert_one", '{"_id": 1}', InsertOneResult(1, acknowledged=False)),
        ("insert_many", '[{"_id": 1}]', InsertManyResult([1], acknowledged=False)),
    ],
)
def test_an_unacknowledged_insert_says_it_was_not_confirmed(
    mongo, soar, asset, monkeypatch, method, data, result
) -> None:
    # With write concern w=0 MongoDB confirms nothing
    monkeypatch.setattr(mongomock.Collection, method, lambda *a, **k: result)

    rows = post_data(_params(data), soar, asset)

    assert soar.message == (
        "Sent the data without acknowledgement (write concern w=0), so MongoDB did "
        "not confirm that it was added"
    )
    assert [r.model_dump(by_alias=True) for r in rows] == [{"_id": 1}]


def test_failed_post_keeps_its_parameters_and_stores_no_row(mongo, soar, asset) -> None:
    result = post_data_action(_params('{"a": not json}'), soar, asset)

    assert isinstance(result, ActionResult)
    assert result.get_status() is False
    assert result.get_param() == {"collection": COLLECTION, "data": '{"a": not json}'}
    # As legacy: no row, so data.*._id never holds None
    assert result.get_data() == []


def test_successful_post_returns_the_output_rows(mongo, soar, asset) -> None:
    rows = post_data_action(_params('{"a": 1}'), soar, asset)

    assert all(isinstance(row, PostDataOutput) for row in rows)
