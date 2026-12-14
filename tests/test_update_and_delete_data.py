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
"""Checks update data and delete data against an in-memory MongoDB."""

import mongomock
import pytest
from pymongo.errors import OperationFailure
from pymongo.results import DeleteResult, UpdateResult
from soar_sdk.action_results import ActionResult
from soar_sdk.exceptions import ActionFailure

from src.actions.delete_data import DeleteDataParams, delete_data, delete_data_action
from src.actions.update_data import UpdateDataParams, update_data, update_data_action

from .conftest import COLLECTION, raise_error


@pytest.fixture
def documents(collection) -> mongomock.Collection:
    collection.insert_many(
        [{"_id": 1, "key1": "a"}, {"_id": 2, "key1": "a"}, {"_id": 3, "key1": "b"}]
    )
    return collection


def _update(filter_text: str, update: str, collection: str = COLLECTION):
    return UpdateDataParams(collection=collection, filter=filter_text, update=update)


def _delete(filter_text: str, collection: str = COLLECTION):
    return DeleteDataParams(collection=collection, filter=filter_text)


# update data


def test_update_changes_every_matching_document(mongo, documents, soar, asset) -> None:
    output = update_data(
        _update('{"key1": "a"}', '{"$set": {"key1": "updated"}}'), soar, asset
    )

    assert [d["key1"] for d in documents.find()] == ["updated", "updated", "b"]
    # No data rows, as legacy: the Modified Count column reads the summary
    assert output == []
    assert soar.summary.modified_count == 2
    assert soar.message == "Successfully updated data"


def test_update_matching_nothing_succeeds_with_zero(
    mongo, documents, soar, asset
) -> None:
    update_data(_update('{"key1": "z"}', '{"$set": {"x": 1}}'), soar, asset)

    assert soar.summary.modified_count == 0


@pytest.mark.parametrize(
    "filter_text, update, message",
    [
        # Like legacy, the update is read first, then the filter
        ("{bad", "{bad", "Unable to load data: "),
        ("{bad", '{"$set": {"x": 1}}', "Unable to load filter: "),
        # One of the app tests' negative checks: an update with no $ operator
        (
            '{"_id": {"$type": "string"}}',
            '{"badoperator": "fail"}',
            "Error updating data: update only works with $ operators",
        ),
    ],
)
def test_bad_update_fails(
    mongo, documents, soar, asset, filter_text, update, message
) -> None:
    with pytest.raises(ActionFailure) as error:
        update_data(_update(filter_text, update), soar, asset)

    assert error.value.message.startswith(message)
    assert soar.summary is None


def test_update_on_a_missing_collection_fails(mongo, documents, soar, asset) -> None:
    with pytest.raises(ActionFailure) as error:
        update_data(_update("{}", '{"$set": {"x": 1}}', "nonexistent"), soar, asset)

    assert error.value.message == "Specified collection does not exist"


def test_failed_update_keeps_its_parameters_and_stores_no_row(
    mongo, documents, soar, asset
) -> None:
    params = _update("{}", '{"badoperator": "fail"}')

    result = update_data_action(params, soar, asset)

    assert isinstance(result, ActionResult)
    assert result.get_status() is False
    assert result.get_param() == params.model_dump()
    assert result.get_data() == []
    assert result.get_message() == (
        "Action failure in update data: "
        "Error updating data: update only works with $ operators"
    )


# delete data


def test_delete_removes_every_matching_document(mongo, documents, soar, asset) -> None:
    output = delete_data(_delete('{"key1": "a"}'), soar, asset)

    assert [d["_id"] for d in documents.find()] == [3]
    assert output == []
    assert soar.summary.deleted_count == 2
    assert soar.message == "Successfully deleted data"


def test_delete_with_exists_filter_empties_the_collection(
    mongo, documents, soar, asset
) -> None:
    # The filter the app tests use to clean up
    delete_data(_delete('{"_id": {"$exists": true}}'), soar, asset)

    assert soar.summary.deleted_count == 3
    assert list(documents.find()) == []


def test_delete_with_bad_filter_fails(mongo, documents, soar, asset) -> None:
    # One of the app tests' negative checks
    with pytest.raises(ActionFailure) as error:
        delete_data(_delete('{"_id": badbsonjson}'), soar, asset)

    assert error.value.message.startswith("Unable to load filter: ")
    assert documents.count_documents({}) == 3


def test_delete_on_a_missing_collection_fails(mongo, documents, soar, asset) -> None:
    with pytest.raises(ActionFailure) as error:
        delete_data(_delete("{}", "nonexistent"), soar, asset)

    assert error.value.message == "Specified collection does not exist"


def test_delete_server_error_fails(mongo, documents, soar, asset, monkeypatch) -> None:
    monkeypatch.setattr(
        mongomock.Collection,
        "delete_many",
        raise_error(OperationFailure("not authorized on soar to execute command")),
    )

    with pytest.raises(ActionFailure) as error:
        delete_data(_delete("{}"), soar, asset)

    assert error.value.message == (
        "Error deleting data: not authorized on soar to execute command"
    )


def test_failed_delete_keeps_its_parameters_and_stores_no_row(
    mongo, documents, soar, asset
) -> None:
    params = _delete('{"_id": badbsonjson}')

    result = delete_data_action(params, soar, asset)

    assert result.get_status() is False
    assert result.get_param() == params.model_dump()
    assert result.get_data() == []


# write concern w=0


@pytest.mark.parametrize(
    "run, method, result, message",
    [
        (
            lambda soar, asset: update_data(
                _update("{}", '{"$set": {"x": 1}}'), soar, asset
            ),
            "update_many",
            UpdateResult({}, acknowledged=False),
            (
                "Sent the update without acknowledgement (write concern w=0), so "
                "MongoDB did not confirm how many documents were updated"
            ),
        ),
        (
            lambda soar, asset: delete_data(_delete("{}"), soar, asset),
            "delete_many",
            DeleteResult({}, acknowledged=False),
            (
                "Sent the delete without acknowledgement (write concern w=0), so "
                "MongoDB did not confirm how many documents were deleted"
            ),
        ),
    ],
    ids=["update", "delete"],
)
def test_an_unacknowledged_write_reports_no_count(
    mongo, documents, soar, asset, monkeypatch, run, method, result, message
) -> None:
    # Reading the count of a w=0 result raises, in legacy too
    monkeypatch.setattr(mongomock.Collection, method, lambda *a, **k: result)

    assert run(soar, asset) == []
    assert soar.message == message
    assert soar.summary is None
