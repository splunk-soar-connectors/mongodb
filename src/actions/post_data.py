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
from typing import Any

from pymongo.errors import BulkWriteError
from soar_sdk.abstract import SOARClient
from soar_sdk.action_results import OutputField
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import Param, Params

from ..asset import Asset
from ..consts import (
    COLLECTION_CEF_TYPE,
    POST_DATA_SUCCESS,
    UNACKNOWLEDGED_WRITE,
)
from ..mongodb_client import (
    MONGO_ERRORS,
    get_collection,
    load_bson,
    open_database,
    to_json,
)
from ..outputs import EXAMPLE_OBJECT_ID, BsonValue, DocumentOutput
from ..results import failed_result


class PostDataParams(Params):
    collection: str = Param(
        description="Collection", primary=True, cef_types=[COLLECTION_CEF_TYPE]
    )
    data: str = Param(description="Data to add, as a JSON string")


class PostDataOutput(DocumentOutput):
    id: BsonValue = OutputField(
        alias="_id", example_values=[EXAMPLE_OBJECT_ID, 1], column_name="New IDs"
    )


class InsertFailure(ActionFailure):
    """A list insert that stopped partway. Keeps the IDs of the documents written."""

    def __init__(self, message: str, new_ids: list[Any]) -> None:
        super().__init__(message)
        self.new_ids = new_ids


def _insert_failure(details: dict[str, Any]) -> str:
    """Say which document failed and how many were written before it.

    Documents are inserted in order and the insert stops at the first error, so
    the documents before it stay written.
    """
    errors = details.get("writeErrors") or []
    if not errors:
        concern = (details.get("writeConcernErrors") or [{}])[0]
        reason = f"write concern error: {concern.get('errmsg', 'unknown error')}"
    else:
        first = errors[0]
        reason = (
            f"document {first.get('index', '?')} failed: "
            f"{first.get('errmsg', 'unknown error')}"
        )
    return (
        f"Unable to add to database: {reason}. "
        f"{details.get('nInserted', 0)} document(s) written."
    )


def post_data(
    params: PostDataParams, soar: SOARClient, asset: Asset
) -> list[PostDataOutput]:
    data = load_bson(params.data, "data")
    if not isinstance(data, dict | list):
        raise ActionFailure("Unable to post data, must be either dict or list")

    with open_database(asset) as database:
        try:
            collection = get_collection(database, params.collection)
            if isinstance(data, dict):
                result = collection.insert_one(data)
                new_ids = [result.inserted_id]
            else:
                result = collection.insert_many(data)
                new_ids = result.inserted_ids
        except BulkWriteError as e:
            # Only insert_many raises this. It inserts in order and stops at the
            # first error, so the first nInserted documents are the ones written;
            # pymongo gave each an _id before sending it
            written = (
                data[: e.details.get("nInserted", 0)] if isinstance(data, list) else []
            )
            new_ids = [doc["_id"] for doc in written if "_id" in doc]
            raise InsertFailure(_insert_failure(e.details), new_ids) from e
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Unable to add to database: {e}") from e

    if result.acknowledged:
        soar.set_message(POST_DATA_SUCCESS)
    else:
        soar.set_message(
            UNACKNOWLEDGED_WRITE.format(what="data", result="that it was added")
        )
    # One row per new document. MongoDB adds an ObjectId _id when the data has
    # none, so data.*._id is always the value to use in later filters
    return [
        PostDataOutput.model_validate({"_id": to_json(new_id)}) for new_id in new_ids
    ]


def post_data_action(params: PostDataParams, soar: SOARClient, asset: Asset):
    """Add data to the database"""
    # Registered as "post data" (see register_actions). No return annotation on
    # purpose: the output schema comes from output_class=PostDataOutput.
    try:
        return post_data(params, soar, asset)
    except ActionFailure as e:
        # When part of a list was written, one row per written document, so a
        # playbook can find or remove them. Otherwise no row, as legacy: a row
        # without _id would put None into data.*._id, which playbooks feed into
        # later filters
        rows = (
            [{"_id": to_json(new_id)} for new_id in e.new_ids]
            if isinstance(e, InsertFailure)
            else None
        )
        return failed_result("post data", params, e, data=rows)
