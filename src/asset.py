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
from soar_sdk.asset import AssetField, BaseAsset


class Asset(BaseAsset):
    # Field names, order and types match the legacy app, so existing assets keep working
    host: str = AssetField(description="Host, Including Port Number", required=True)
    database: str = AssetField(description="Database", required=True)
    username: str | None = AssetField(description="Username", required=False)
    password: str | None = AssetField(
        description="Password", required=False, sensitive=True
    )
    auth_fields: str | None = AssetField(
        description="JSON String for Other Authentication Fields", required=False
    )
