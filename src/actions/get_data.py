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


class ReadFailure(ActionFailure):
    """Reading stopped partway. Keeps the documents read before the error."""

    def __init__(self, message: str, documents: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.documents = documents


def get_data(
    params: GetDataParams, soar: SOARClient, asset: Asset
) -> list[GetDataOutput]:
    # A blank filter returns every document, as legacy did
    query = load_bson(params.filter, "filter") if params.filter else None

    with open_database(asset) as database:
        collection = get_existing_collection(database, params.collection)
        documents: list[dict[str, Any]] = []
        # As legacy did, a failed result keeps the documents already read.
        # pymongo reads in batches (101 documents, then larger ones), so a
        # document it can't decode, such as a date past year 9999, loses the
        # rest of its batch too.
        try:
            for document in collection.find(query):
                try:
                    documents.append(to_json(document))
                except MONGO_ERRORS as e:
                    # Legacy's message for a document it couldn't convert.
                    # ReadFailure isn't a MONGO_ERRORS, so it passes the outer except
                    raise ReadFailure(
                        f"Error serializing query results: {e}", documents
                    ) from e
        except MONGO_ERRORS as e:
            raise ReadFailure(f"Error fetching data: {e}", documents) from e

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
        documents = e.documents if isinstance(e, ReadFailure) else None
        return failed_result("get data", params, e, data=documents)
