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
from soar_sdk.abstract import SOARClient
from soar_sdk.action_results import OutputField
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import Param, Params

from ..asset import Asset
from ..consts import (
    COLLECTION_CEF_TYPE,
    POST_DATA_SUCCESS,
    STATUS_SUCCESS,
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
    # Field order sets the table column order: New IDs, then Status, as legacy
    id: BsonValue = OutputField(
        alias="_id", example_values=[EXAMPLE_OBJECT_ID, 1], column_name="New IDs"
    )
    # Legacy's Status column showed the action status; SDK tables only show output
    # fields, so it is stored on each new-document row
    status: str | None = OutputField(
        example_values=[STATUS_SUCCESS], column_name="Status"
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
                new_ids = [collection.insert_one(data).inserted_id]
            else:
                new_ids = collection.insert_many(data).inserted_ids
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Unable to add to database: {e}") from e

    soar.set_message(POST_DATA_SUCCESS)
    # One row per new document. MongoDB adds an ObjectId _id when the data has
    # none, so data.*._id is always the value to use in later filters
    return [
        PostDataOutput.model_validate(
            {"_id": to_json(new_id), "status": STATUS_SUCCESS}
        )
        for new_id in new_ids
    ]


def post_data_action(params: PostDataParams, soar: SOARClient, asset: Asset):
    """Add data to the database"""
    # Registered as "post data" (see register_actions). No return annotation on
    # purpose: the output schema comes from output_class=PostDataOutput.
    try:
        return post_data(params, soar, asset)
    except ActionFailure as e:
        # No data row, as legacy: a row without _id would put None into
        # data.*._id, which playbooks feed into later filters
        return failed_result("post data", params, e)
