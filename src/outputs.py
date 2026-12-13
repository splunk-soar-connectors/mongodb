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
import itertools
from collections.abc import Iterator
from typing import Annotated, Any, Self

from pydantic import (
    ConfigDict,
    PlainSerializer,
    PlainValidator,
    PrivateAttr,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    ValidatorFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from soar_sdk.action_results import (
    ActionOutput,
    OutputField,
    OutputFieldSpecification,
)


def _as_is(value: Any) -> Any:
    return value


# A BSON value in MongoDB Extended JSON, kept exactly as MongoDB returned it.
# A document _id is usually an ObjectId, stored as {"$oid": "..."}, but it can
# also be a number, text or a document. SDK output fields allow one type only, so
# the manifest calls it a string (as legacy's get data did) and the value is
# neither checked nor converted.
BsonValue = Annotated[str | None, PlainValidator(_as_is), PlainSerializer(_as_is)]

# Example ObjectId, from legacy's manifest
EXAMPLE_OBJECT_ID = "5a345b47f059c578423564b4"


class DocumentOutput(ActionOutput):
    """A MongoDB document, stored as MongoDB Extended JSON like legacy stored it.

    Documents can have any fields, so every field is kept, not only _id. A field
    is matched by its stored name only: a document field called "id" stays "id".
    """

    model_config = ConfigDict(populate_by_name=False, extra="allow")

    id: BsonValue = OutputField(alias="_id", example_values=[EXAMPLE_OBJECT_ID])

    # Replaces the SDK's validator of the same name, which adds None for every
    # missing field. Here that would store "_id": null, plus a separate "id": null
    # field, for a document without _id (for example from a view that leaves it out)
    @model_validator(mode="before")
    @classmethod
    def _apply_optional_defaults(cls, values: Any) -> Any:
        return values

    # Whether the document had an _id. Not model_fields_set: it also counts a
    # document's own "id" field, which is stored as an extra field
    _has_id: bool = PrivateAttr(default=True)

    @model_validator(mode="wrap")
    @classmethod
    def _note_missing_id(
        cls, values: Any, handler: ValidatorFunctionWrapHandler
    ) -> Self:
        output = handler(values)
        if isinstance(values, dict):
            output._has_id = "_id" in values
        return output

    @model_serializer(mode="wrap")
    def _leave_out_missing_id(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> dict[str, Any]:
        data = handler(self)
        if not self._has_id and info.by_alias:
            data.pop("_id", None)
        return data

    @classmethod
    def _to_json_schema(
        cls,
        parent_datapath: str = "action_result.data.*",
        column_order_counter: itertools.count | None = None,
    ) -> Iterator[OutputFieldSpecification]:
        # Also list _id.$oid, the ObjectId text, as legacy's manifest did, so the
        # playbook editor offers it. A field cannot be both a value and a document,
        # so it is added here.
        for spec in super()._to_json_schema(parent_datapath, column_order_counter):
            yield spec
            if spec["data_path"] == f"{parent_datapath}._id":
                yield OutputFieldSpecification(
                    data_path=f"{parent_datapath}._id.$oid",
                    data_type="string",
                    example_values=[EXAMPLE_OBJECT_ID],
                )
