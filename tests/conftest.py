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
"""Shared helpers for the MongoDB unit tests.

None of these tests need a MongoDB server. The `mongo` fixture swaps
pymongo.MongoClient for mongomock, an in-memory MongoDB that answers the same
calls and raises pymongo's own errors, so the app's real code runs end to end.
"""

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import mongomock
import pytest
from mongomock.store import ServerStore

from src import mongodb_client

# Not real credentials. Tests use them to check where they are (and are not) sent.
FAKE_USERNAME = "soar-test"
FAKE_PASSWORD = "fake-test-password"  # pragma: allowlist secret

HOST = "mongodb://mongo.example:27017"
DATABASE = "soar"
COLLECTION = "mongotable"


@dataclass
class FakeMongo:
    """Stands in for pymongo.MongoClient.

    Every client it creates shares one in-memory server, so data written by one
    action is there for the next. It records how each client was created and
    whether it was closed.
    """

    store: ServerStore = field(default_factory=ServerStore)
    created: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    clients: list["TrackedClient"] = field(default_factory=list)

    def __call__(self, host: str, **options: Any) -> "TrackedClient":
        self.created.append((host, options))
        client = TrackedClient(host, _store=self.store, **options)
        self.clients.append(client)
        return client

    @property
    def options(self) -> dict[str, Any]:
        """Options of the last client the app created."""
        return self.created[-1][1]

    def database(self, name: str = DATABASE) -> mongomock.Database:
        """The database, for tests to seed and check data directly."""
        return mongomock.MongoClient(HOST, _store=self.store)[name]


class TrackedClient(mongomock.MongoClient):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.closed = False

    def close(self) -> None:
        self.closed = True
        super().close()


@pytest.fixture
def mongo(monkeypatch) -> FakeMongo:
    fake = FakeMongo()
    monkeypatch.setattr(mongodb_client.pymongo, "MongoClient", fake)
    return fake


@pytest.fixture
def collection(mongo) -> mongomock.Collection:
    """An existing collection with no documents yet."""
    mongo.database().create_collection(COLLECTION)
    return mongo.database()[COLLECTION]


class FakeSoar:
    """Stands in for the SOAR client. Records the summary and message an action sets."""

    def __init__(self) -> None:
        self.summary = None
        self.message = None

    def set_summary(self, summary: Any) -> None:
        self.summary = summary

    def set_message(self, message: str) -> None:
        self.message = message


@pytest.fixture
def soar() -> FakeSoar:
    return FakeSoar()


def make_asset(**overrides: Any) -> SimpleNamespace:
    """An asset like a configured MongoDB asset. Actions only read these."""
    values = {
        "host": HOST,
        "database": DATABASE,
        "username": FAKE_USERNAME,
        "password": FAKE_PASSWORD,
        "auth_fields": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture
def asset() -> SimpleNamespace:
    return make_asset()


def raise_error(error: Exception):
    """A replacement method that raises the given error, to simulate a server failure."""

    def method(*args: Any, **kwargs: Any) -> Any:
        raise error

    return method
