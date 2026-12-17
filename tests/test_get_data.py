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
"""Checks get data against an in-memory MongoDB."""

import datetime

import mongomock
import pytest
from bson import ObjectId
from bson.errors import InvalidBSON
from soar_sdk.action_results import ActionResult
from soar_sdk.exceptions import ActionFailure

from src.actions.get_data import (
    GetDataOutput,
    GetDataParams,
    get_data,
    get_data_action,
)
from src.mongodb_client import to_json

from .conftest import COLLECTION

OID = ObjectId("5a345b47f059c578423564b4")


@pytest.fixture
def documents(collection) -> list[dict]:
    docs = [
        {"_id": OID, "key1": "one", "status": "open", "id": 5},
        {
            "_id": 2,
            "key1": "two",
            "nested": {"when": datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)},
        },
        {"_id": "three", "key1": "trashman"},
    ]
    collection.insert_many(docs)
    return docs


def _run(soar, asset, filter_text: str | None = None, collection: str = COLLECTION):
    rows = get_data(
        GetDataParams(collection=collection, filter=filter_text), soar, asset
    )
    return [row.model_dump(by_alias=True) for row in rows]


@pytest.mark.parametrize("blank", [None, ""])
def test_blank_filter_returns_every_document(
    mongo, documents, soar, asset, blank
) -> None:
    rows = _run(soar, asset, blank)

    assert [row["key1"] for row in rows] == ["one", "two", "trashman"]
    assert soar.summary.total_records == 3
    assert soar.summary.message == "Successfully got data"
    # Legacy set no message of its own
    assert soar.message is None


def test_documents_are_stored_whole_as_extended_json(
    mongo, documents, soar, asset
) -> None:
    rows = _run(soar, asset)

    # A document field called "id" or "status" is kept as it is
    assert rows[0] == {
        "_id": {"$oid": "5a345b47f059c578423564b4"},
        "key1": "one",
        "status": "open",
        "id": 5,
    }
    assert rows[1] == {
        "_id": 2,
        "key1": "two",
        "nested": {"when": {"$date": "2026-12-01T00:00:00Z"}},
    }
    assert rows[2]["_id"] == "three"


def test_filter_matches_documents(mongo, documents, soar, asset) -> None:
    rows = _run(soar, asset, '{"key1": "trashman"}')

    assert [row["_id"] for row in rows] == ["three"]
    assert soar.summary.total_records == 1


def test_filter_by_object_id(mongo, documents, soar, asset) -> None:
    # The _id that post data returns can be pasted into a filter
    rows = _run(soar, asset, '{"_id": {"$oid": "5a345b47f059c578423564b4"}}')

    assert [row["key1"] for row in rows] == ["one"]


def test_no_match_succeeds_with_no_rows(mongo, documents, soar, asset) -> None:
    assert _run(soar, asset, '{"key1": "nobody"}') == []
    assert soar.summary.total_records == 0


def test_missing_collection_fails(mongo, collection, soar, asset) -> None:
    # One of the app tests' negative checks
    with pytest.raises(ActionFailure) as error:
        _run(soar, asset, collection="nonexistent")

    assert error.value.message == "Specified collection does not exist"


@pytest.mark.parametrize(
    "filter_text, message",
    [
        ("{bad json", "Unable to load filter: "),
        ("5", "Error fetching data: filter must be an instance of dict"),
        ('{"$badop": 1}', "Error fetching data: unknown top level operator"),
    ],
)
def test_bad_filter_fails(mongo, documents, soar, asset, filter_text, message) -> None:
    with pytest.raises(ActionFailure) as error:
        _run(soar, asset, filter_text)

    assert error.value.message.startswith(message)


def test_failed_get_keeps_its_parameters(mongo, collection, soar, asset) -> None:
    params = GetDataParams(collection="nonexistent", filter="")

    result = get_data_action(params, soar, asset)

    assert isinstance(result, ActionResult)
    assert result.get_status() is False
    assert result.get_param() == {"collection": "nonexistent", "filter": ""}
    # The SDK names the action in front of the message, as for any failure
    assert result.get_message().endswith(": Specified collection does not exist")
    assert result.get_data() == []


def test_a_read_error_partway_keeps_the_documents_already_read(
    mongo, collection, monkeypatch, soar, asset
) -> None:
    # Like a document pymongo can't decode in a later batch: legacy kept the
    # rows it had read, under a failed status
    def find(self, *args, **kwargs):
        yield {"_id": OID, "n": 1}
        yield {"_id": 2, "n": 2}
        raise InvalidBSON("year 275760 is out of range")

    monkeypatch.setattr(mongomock.Collection, "find", find)

    result = get_data_action(
        GetDataParams(collection=COLLECTION, filter=""), soar, asset
    )

    assert result.get_status() is False
    assert result.get_message().endswith(
        ": Error fetching data: year 275760 is out of range"
    )
    assert result.get_param() == {"collection": COLLECTION, "filter": ""}
    assert result.get_data() == [
        {"_id": {"$oid": str(OID)}, "n": 1},
        {"_id": 2, "n": 2},
    ]


def test_a_document_that_cant_be_converted_says_so_and_keeps_earlier_rows(
    mongo, collection, monkeypatch, soar, asset
) -> None:
    def failing_to_json(document):
        if document["_id"] == 2:
            raise ValueError("cannot convert")
        return to_json(document)

    monkeypatch.setattr(
        mongomock.Collection, "find", lambda *a, **k: iter([{"_id": 1}, {"_id": 2}])
    )
    monkeypatch.setattr("src.actions.get_data.to_json", failing_to_json)

    result = get_data_action(
        GetDataParams(collection=COLLECTION, filter=""), soar, asset
    )

    assert result.get_status() is False
    # Legacy's message for this case
    assert result.get_message().endswith(
        ": Error serializing query results: cannot convert"
    )
    assert result.get_data() == [{"_id": 1}]


def test_a_read_error_on_the_first_batch_keeps_no_rows(
    mongo, collection, monkeypatch, soar, asset
) -> None:
    monkeypatch.setattr(
        mongomock.Collection,
        "find",
        lambda self, *a, **k: iter_raising(InvalidBSON("year 275760 is out of range")),
    )

    result = get_data_action(
        GetDataParams(collection=COLLECTION, filter=""), soar, asset
    )

    assert result.get_status() is False
    assert result.get_data() == []


def iter_raising(error: Exception):
    raise error
    yield  # makes this a generator, so the error comes while reading


def test_a_document_field_called_id_is_never_read_as_its_id() -> None:
    # Only the stored name "_id" fills the _id field; "id" stays a field of its own
    stored = GetDataOutput.model_validate({"id": 5, "key1": "x"}).model_dump(
        by_alias=True
    )

    assert stored == {"id": 5, "key1": "x"}


def test_a_document_without_id_is_stored_as_it_is() -> None:
    # A view can leave _id out. The SDK would add None for the missing field, and
    # because "id" is only the field's Python name, also a separate "id" field
    stored = GetDataOutput.model_validate({"key1": "x"}).model_dump(by_alias=True)

    assert stored == {"key1": "x"}


def test_a_document_with_a_null_id_keeps_it() -> None:
    stored = GetDataOutput.model_validate({"_id": None, "key1": "x"}).model_dump(
        by_alias=True
    )

    assert stored == {"_id": None, "key1": "x"}
