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
import json
from typing import Any

from ..actions.get_data import GetDataOutput


def _cell(value: Any) -> str:
    """Text for one table cell. Nested values are shown as JSON, e.g. {"$oid": "..."}."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value)


def display_query_results(outputs: list[GetDataOutput]) -> dict:
    """Render get data as one table: a column per document field, a row per document.

    Same layout as legacy: documents can have different fields, so the columns
    are every field found in any document, sorted by name (ignoring case).
    """
    documents = [output.model_dump(by_alias=True) for output in outputs]
    headers = sorted({key for document in documents for key in document}, key=str.lower)
    rows = [
        [_cell(document.get(header)) for header in headers] for document in documents
    ]
    return {"headers": headers, "rows": rows}
