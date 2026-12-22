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

"""The make request action, limited to the existing run command contract."""

import json
from typing import Any

from pydantic import ValidationError
from soar_sdk.abstract import SOARClient
from soar_sdk.action_results import MakeRequestOutput
from soar_sdk.exceptions import ActionFailure
from soar_sdk.params import MakeRequestParams

from ..asset import Asset
from .run_command import RunCommandParams, run_command

_RUN_COMMAND_FIELDS = frozenset(RunCommandParams.model_fields)
_MAKE_REQUEST_FIELDS = frozenset({"body", "endpoint", "http_method"})


def _parse_body(body: str | None) -> RunCommandParams:
    if not body:
        raise ActionFailure(
            "body must be a JSON object containing run command parameters"
        )

    try:
        values: Any = json.loads(body)
    except (TypeError, json.JSONDecodeError) as e:
        raise ActionFailure(
            "body must be a JSON object containing run command parameters"
        ) from e

    if not isinstance(values, dict):
        raise ActionFailure(
            "body must be a JSON object containing run command parameters"
        )

    extra_fields = sorted(set(values) - _RUN_COMMAND_FIELDS)
    if extra_fields:
        names = ", ".join(extra_fields)
        raise ActionFailure(f"Unsupported make request body parameter(s): {names}")

    try:
        return RunCommandParams.model_validate(values)
    except ValidationError as e:
        fields = sorted(
            {
                str(error["loc"][0])
                for error in e.errors()
                if error.get("loc")
            }
        )
        names = ", ".join(fields) if fields else "body"
        raise ActionFailure(f"Invalid run command parameter(s) in body: {names}") from e


def make_request(
    params: MakeRequestParams, soar: SOARClient, asset: Asset
) -> MakeRequestOutput:
    """Run a command from a JSON body with the same contract as run command."""
    extra_params = sorted(set(params.model_fields_set) - _MAKE_REQUEST_FIELDS)
    if extra_params:
        names = ", ".join(extra_params)
        raise ActionFailure(f"Unsupported make request parameter(s): {names}")

    if params.http_method != "POST" or params.endpoint != "/run_command":
        raise ActionFailure("Use POST /run_command; put command parameters in body")

    command_params = _parse_body(params.body)
    output = run_command(command_params, soar, asset)
    response_body = json.dumps(
        output.model_dump(mode="json", by_alias=True, exclude_none=True),
        separators=(",", ":"),
    )
    return MakeRequestOutput(status_code=200, response_body=response_body)
