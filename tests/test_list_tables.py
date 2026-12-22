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
"""Checks list tables against an in-memory MongoDB."""

import mongomock
import pytest
from pymongo.errors import OperationFailure
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import Params

from src.actions.list_tables import list_tables

from .conftest import COLLECTION, raise_error


def test_lists_every_collection(mongo, collection, soar, asset) -> None:
    mongo.database().create_collection("other")

    rows = list_tables(Params(), soar, asset)

    assert sorted(row.collection for row in rows) == [COLLECTION, "other"]
    assert soar.message == "Successfully listed collections"


def test_empty_database_succeeds_with_no_rows(mongo, soar, asset) -> None:
    assert list_tables(Params(), soar, asset) == []
    assert soar.message == "Successfully listed collections"


def test_listing_error_fails(mongo, soar, asset, monkeypatch) -> None:
    monkeypatch.setattr(
        mongomock.Database,
        "list_collection_names",
        raise_error(OperationFailure("Authentication failed.")),
    )

    with pytest.raises(ActionFailure) as error:
        list_tables(Params(), soar, asset)

    assert error.value.message == "Error listing collections: Authentication failed."
