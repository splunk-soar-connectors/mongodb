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
from ..consts import COLLECTION_CEF_TYPE, UPDATE_DATA_SUCCESS
from ..mongodb_client import (
    MONGO_ERRORS,
    get_existing_collection,
    load_bson,
    open_database,
)
from ..results import failed_result


class UpdateDataParams(Params):
    collection: str = Param(
        description="Collection", primary=True, cef_types=[COLLECTION_CEF_TYPE]
    )
    filter: str = Param(description="Update all documents matching this filter")
    update: str = Param(description="The updates to apply")


class UpdateDataOutput(ActionOutput):
    # Legacy's table showed the action message and summary.modified_count. SDK
    # tables only show output fields, so both are stored on the row too.
    # Field order sets the table column order: Message, then Modified Count
    message: str | None = OutputField(
        example_values=[UPDATE_DATA_SUCCESS], column_name="Message"
    )
    modified_count: int | None = OutputField(
        example_values=[1], column_name="Modified Count"
    )


class UpdateDataSummary(ActionOutput):
    modified_count: int | None = OutputField(example_values=[1])


def update_data(
    params: UpdateDataParams, soar: SOARClient, asset: Asset
) -> UpdateDataOutput:
    # Same order and messages as legacy: the update, then the filter
    update = load_bson(params.update, "data")
    query = load_bson(params.filter, "filter")

    with open_database(asset) as database:
        collection = get_existing_collection(database, params.collection)
        try:
            result = collection.update_many(query, update)
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error updating data: {e}") from e

    soar.set_summary(UpdateDataSummary(modified_count=result.modified_count))
    soar.set_message(UPDATE_DATA_SUCCESS)
    return UpdateDataOutput(
        message=UPDATE_DATA_SUCCESS, modified_count=result.modified_count
    )


def update_data_action(params: UpdateDataParams, soar: SOARClient, asset: Asset):
    """Update documents which match a given filter"""
    # Registered as "update data" (see register_actions). No return annotation on
    # purpose: the output schema comes from output_class=UpdateDataOutput.
    try:
        return update_data(params, soar, asset)
    except ActionFailure as e:
        # Keep the error in the Message column, where legacy showed it
        return failed_result("update data", params, e, message_field="message")
