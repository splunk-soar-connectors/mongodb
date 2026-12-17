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
from soar_sdk.exceptions import ActionFailure
from soar_sdk.logging import getLogger

from .asset import Asset
from .consts import PING_COMMAND, TEST_CONNECTIVITY_PASSED
from .mongodb_client import MONGO_ERRORS, open_database

logger = getLogger()


def run_test_connectivity(soar: SOARClient, asset: Asset) -> None:
    # Same steps and messages as legacy
    logger.progress("Test connection to MongoDB server...")
    with open_database(asset) as database:
        client = database.client
        try:
            client.admin.command(PING_COMMAND)
        except MONGO_ERRORS as e:
            raise ActionFailure(
                f"Unable to establish connection to MongoDB server: {e}"
            ) from e

        logger.progress("Getting db names")
        try:
            database_names = client.list_database_names()
        except MONGO_ERRORS as e:
            raise ActionFailure(f"Error listing databases: {e}") from e

    if asset.database not in database_names:
        # MongoDB creates the database on the first post data
        logger.progress("Warning: specified database not found in MongoDB")

    logger.progress(TEST_CONNECTIVITY_PASSED)
