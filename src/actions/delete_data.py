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
from soar_sdk.action_results import ActionOutput, OutputField
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import Param, Params

from ..asset import Asset
from ..consts import COLLECTION_CEF_TYPE, DELETE_DATA_SUCCESS
from ..mongodb_client import (
    MONGO_ERRORS,
    get_existing_collection,
    load_bson,
    open_database,
)
from ..results import failed_result


class DeleteDataParams(Params):
    collection: str = Param(
        description="Collection", primary=True, cef_types=[COLLECTION_CEF_TYPE]
    )
    filter: str = Param(description="Delete all documents matching this filter")


class DeleteDataOutput(ActionOutput):
    # Legacy's table showed the action message and summary.deleted_count. SDK
    # tables only show output fields, so both are stored on the row too.
    # Field order sets the table column order: Message, then Deleted Count
    message: str | None = OutputField(
        example_values=[DELETE_DATA_SUCCESS], column_name="Message"
    )
    deleted_count: int | None = OutputField(
        example_values=[1], column_name="Deleted Count"
    )


class DeleteDataSummary(ActionOutput):
    deleted_count: int | None = OutputField(example_values=[1])


def delete_data(
    params: DeleteDataParams, soar: SOARClient, asset: Asset
) -> DeleteDataOutput:
    query = load_bson(params.filter, "filter")

    with open_database(asset) as database:
        collection = get_existing_collection(database, params.collection)
        try:
            result = collection.delete_many(query)
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error deleting data: {e}") from e

    soar.set_summary(DeleteDataSummary(deleted_count=result.deleted_count))
    soar.set_message(DELETE_DATA_SUCCESS)
    return DeleteDataOutput(
        message=DELETE_DATA_SUCCESS, deleted_count=result.deleted_count
    )


def delete_data_action(params: DeleteDataParams, soar: SOARClient, asset: Asset):
    """Delete documents which match a given filter"""
    # Registered as "delete data" (see register_actions). No return annotation on
    # purpose: the output schema comes from output_class=DeleteDataOutput.
    try:
        return delete_data(params, soar, asset)
    except ActionFailure as e:
        # Keep the error in the Message column, where legacy showed it
        return failed_result("delete data", params, e, message_field="message")
