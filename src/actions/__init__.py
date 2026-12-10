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
from soar_sdk.app import App

from ..views.get_data import display_query_results
from .delete_data import DeleteDataOutput, DeleteDataSummary, delete_data_action
from .get_data import GetDataOutput, GetDataSummary, get_data_action
from .list_tables import list_tables
from .post_data import PostDataOutput, post_data_action
from .run_mongo_command import (
    RunMongoCommandOutput,
    RunMongoCommandParams,
    RunMongoCommandSummary,
    run_mongo_command_action,
)
from .update_data import UpdateDataOutput, UpdateDataSummary, update_data_action


def register_actions(app: App) -> App:
    """Register every MongoDB action on the given app and return it.

    Names, identifiers, types, read-only flags and descriptions match the legacy
    app, so playbooks keep working. Registered in the legacy order.
    """
    app.register_action(
        action=post_data_action,
        name="post data",
        identifier="post_data",
        output_class=PostDataOutput,
        description="Add data to the database",
        action_type="generic",
        read_only=False,
        render_as="table",
    )
    app.register_action(
        action=get_data_action,
        name="get data",
        identifier="get_data",
        output_class=GetDataOutput,
        description="Get data from the database",
        verbose="By leaving the <b>filter</b> parameter blank, all documents in the collection will be returned.",
        action_type="investigate",
        read_only=True,
        summary_type=GetDataSummary,
        view_handler=display_query_results,
        view_template="mongodb_display_results.html",
    )
    app.register_action(
        action=update_data_action,
        name="update data",
        identifier="update_data",
        output_class=UpdateDataOutput,
        description="Update documents which match a given filter",
        verbose="All documents which match the <b>filter</b> parameter will be updated.",
        action_type="generic",
        read_only=False,
        summary_type=UpdateDataSummary,
        render_as="table",
    )
    app.register_action(
        action=delete_data_action,
        name="delete data",
        identifier="delete_data",
        output_class=DeleteDataOutput,
        description="Delete documents which match a given filter",
        verbose="All documents which match the <b>filter</b> parameter will be deleted.",
        action_type="generic",
        read_only=False,
        summary_type=DeleteDataSummary,
        render_as="table",
    )
    app.register_action(
        action=list_tables,
        description="List all the collections in the database",
        action_type="investigate",
        read_only=True,
        render_as="table",
    )
    # New in the SDK app
    app.register_action(
        action=run_mongo_command_action,
        name="run mongo command",
        identifier="run_mongo_command",
        params_class=RunMongoCommandParams,
        output_class=RunMongoCommandOutput,
        description="Run a MongoDB database command on the asset's database",
        verbose=(
            "Only read-only commands run unless <b>allow_writes</b> is checked. "
            "A find or aggregate reply holds only the first batch of results."
        ),
        action_type="generic",
        read_only=False,
        summary_type=RunMongoCommandSummary,
        render_as="json",
    )
    return app
