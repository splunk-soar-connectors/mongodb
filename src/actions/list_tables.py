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
from soar_sdk.params import Params

from ..asset import Asset
from ..consts import COLLECTION_CEF_TYPE, LIST_TABLES_SUCCESS
from ..mongodb_client import MONGO_ERRORS, open_database


class ListTablesOutput(ActionOutput):
    collection: str | None = OutputField(
        cef_types=[COLLECTION_CEF_TYPE],
        example_values=["testcollect"],
        column_name="Collection Name",
    )


def list_tables(
    params: Params, soar: SOARClient, asset: Asset
) -> list[ListTablesOutput]:
    """List all the collections in the database"""
    with open_database(asset) as database:
        try:
            names = database.list_collection_names()
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error listing collections: {e}") from e

    soar.set_message(LIST_TABLES_SUCCESS)
    return [ListTablesOutput(collection=name) for name in names]
