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
"""Checks test connectivity against an in-memory MongoDB."""

import mongomock
import pytest
from pymongo.errors import OperationFailure, ServerSelectionTimeoutError
from soar_sdk.exceptions import ActionFailure

from src import test_connectivity
from src.test_connectivity import run_test_connectivity

from .conftest import raise_error


@pytest.fixture
def progress(monkeypatch) -> list[str]:
    messages: list[str] = []
    monkeypatch.setattr(test_connectivity.logger, "progress", messages.append)
    return messages


def test_connectivity_passes_with_the_legacy_messages(
    mongo, collection, soar, asset, progress
) -> None:
    run_test_connectivity(soar, asset)

    # The app tests look for "Test connectivity passed"
    assert progress == [
        "Test connection to MongoDB server...",
        "Getting db names",
        "Test connectivity passed",
    ]
    assert mongo.clients[0].closed is True


def test_missing_database_is_a_warning_not_a_failure(
    mongo, soar, asset, progress
) -> None:
    # MongoDB creates the database on the first post data
    run_test_connectivity(soar, asset)

    assert "Warning: specified database not found in MongoDB" in progress
    assert progress[-1] == "Test connectivity passed"


def test_unreachable_server_fails(mongo, soar, asset, monkeypatch) -> None:
    monkeypatch.setattr(
        mongomock.Database,
        "command",
        raise_error(ServerSelectionTimeoutError("mongo.example:27017: timed out")),
    )

    with pytest.raises(ActionFailure) as error:
        run_test_connectivity(soar, asset)

    assert error.value.message == (
        "Unable to establish connection to MongoDB server: "
        "mongo.example:27017: timed out"
    )


def test_listing_databases_fails(mongo, collection, soar, asset, monkeypatch) -> None:
    monkeypatch.setattr(
        mongomock.MongoClient,
        "list_database_names",
        raise_error(OperationFailure("not authorized on admin")),
    )

    with pytest.raises(ActionFailure) as error:
        run_test_connectivity(soar, asset)

    assert error.value.message == "Error listing databases: not authorized on admin"
