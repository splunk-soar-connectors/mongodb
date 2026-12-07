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

# Used by every action's collection parameter and by list tables' output, so
# contextual actions can pass a collection name on (same as legacy).
COLLECTION_CEF_TYPE = "mongodb collection"

# Used by post data for its Status table column.
STATUS_SUCCESS = "success"

# Action messages, word for word from legacy: the app tests and playbooks may
# match on them.
# Used by src/test_connectivity.py.
TEST_CONNECTIVITY_PASSED = "Test connectivity passed"
# Used by src/actions/post_data.py.
POST_DATA_SUCCESS = "Successfully added to database"
# Used by src/actions/get_data.py, in the summary (legacy left the message empty).
GET_DATA_SUCCESS = "Successfully got data"
# Used by src/actions/update_data.py.
UPDATE_DATA_SUCCESS = "Successfully updated data"
# Used by src/actions/delete_data.py.
DELETE_DATA_SUCCESS = "Successfully deleted data"
# Used by src/actions/list_tables.py.
LIST_TABLES_SUCCESS = "Successfully listed collections"

# Used by src/actions/make_request.py. MongoDB has no HTTP API: GET runs a
# read-only database command and POST runs any command.
MAKE_REQUEST_METHODS = ("GET", "POST")
# Reported as status_code when the command ran (a failed command fails the action)
MAKE_REQUEST_STATUS_CODE = 200
# Commands GET may run, in lower case. They only read data or server status.
MAKE_REQUEST_READ_ONLY_COMMANDS = frozenset(
    {
        "aggregate",
        "buildinfo",
        "collstats",
        "connectionstatus",
        "count",
        "dbstats",
        "distinct",
        "find",
        "hello",
        "listcollections",
        "listindexes",
        "ping",
        "serverstatus",
    }
)
# Aggregation stages that write their results to a collection
MAKE_REQUEST_WRITE_STAGES = frozenset({"$out", "$merge"})

# Seconds make request waits to close a leftover cursor before giving up
MAKE_REQUEST_CLOSE_CURSOR_TIMEOUT = 5

# Used by src/mongodb_client.py: the command test connectivity sends to check the
# server answers. Every MongoDB version supports it.
PING_COMMAND = "ping"
