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
from ..consts import COLLECTION_CEF_TYPE, GET_DATA_SUCCESS
from ..mongodb_client import (
    MONGO_ERRORS,
    get_existing_collection,
    load_bson,
    open_database,
    to_json,
)
from ..outputs import DocumentOutput
from ..results import failed_result


class GetDataParams(Params):
    collection: str = Param(
        description="Collection", primary=True, cef_types=[COLLECTION_CEF_TYPE]
    )
    filter: str | None = Param(description="Filter for documents", required=False)


class GetDataOutput(DocumentOutput):
    """One document that matched the filter, with all of its fields."""


class GetDataSummary(ActionOutput):
    total_records: int | None = OutputField(example_values=[1])
    message: str | None = OutputField(example_values=[GET_DATA_SUCCESS])


def get_data(
    params: GetDataParams, soar: SOARClient, asset: Asset
) -> list[GetDataOutput]:
    # A blank filter returns every document, as legacy did
    query = load_bson(params.filter, "filter") if params.filter else None

    with open_database(asset) as database:
        collection = get_existing_collection(database, params.collection)
        try:
            documents = [to_json(document) for document in collection.find(query)]
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error fetching data: {e}") from e

    # Legacy set only the summary, and left the message to be built from it
    soar.set_summary(
        GetDataSummary(total_records=len(documents), message=GET_DATA_SUCCESS)
    )
    return [GetDataOutput.model_validate(document) for document in documents]


def get_data_action(params: GetDataParams, soar: SOARClient, asset: Asset):
    """Get data from the database"""
    # Registered as "get data" (see register_actions). No return annotation on
    # purpose: the output schema comes from output_class=GetDataOutput.
    try:
        return get_data(params, soar, asset)
    except ActionFailure as e:
        return failed_result("get data", params, e)
