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
from soar_sdk.app import App

from .actions import register_actions
from .actions.make_request import make_request
from .asset import Asset
from .test_connectivity import run_test_connectivity


def create_mongodb_app() -> App:
    app = App(
        name="MongoDB",
        app_type="information",
        logo="logo_mongodb.svg",
        logo_dark="logo_mongodb_dark.svg",
        product_vendor="MongoDB",
        product_name="MongoDB",
        publisher="Splunk",
        appid="2fc28a82-a03c-42cc-a797-60faa53ea976",
        fips_compliant=True,
        encrypt_cache_state=True,
        encrypt_ingest_state=True,
        asset_cls=Asset,
    )

    @app.test_connectivity()
    def test_connectivity(soar: SOARClient, asset: Asset) -> None:
        """Validate the asset configuration for connectivity using supplied configuration"""
        run_test_connectivity(soar, asset)

    register_actions(app)
    app.make_request()(make_request)
    return app


app: App = create_mongodb_app()


if __name__ == "__main__":
    app.cli()
