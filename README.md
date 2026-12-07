# MongoDB

Publisher: Splunk <br>
Connector Version: 2.0.13 <br>
Product Vendor: MongoDB <br>
Product Name: MongoDB <br>
Minimum Product Version: 7.0.0

This app supports CRUD operations in a MongoDB database

This app will ignore the HTTP_PROXY and HTTPS_PROXY environment variables, as it does not use HTTP
to connect to the database.

### Supported MongoDB Versions

This app uses PyMongo 4.20, which supports MongoDB server 4.4 and later.

### Connecting

The **host** can be a host name with a port (for example `mongodb.example.com:27017`) or a MongoDB
connection string (for example `mongodb://mongodb.example.com:27017/?authSource=admin`). A username
and password in the connection string are used when the **username** and **password** fields are
blank; when the fields are set, they are used instead. **auth_fields** takes a JSON object of other
PyMongo client options, for example `{"authSource": "admin", "tls": true}`.

### On Creating New Databases and Collections

When creating a new asset, you must specify something for the **database** parameter, which will be
the name of the database. If you specify one which does not currently exist, then the app will carry
on as normal (though there will be a warning in the test connectivity modal). After running a **post
data** action, then that database will be created. Similarly, by specifying a **collection** which
does not currently exist as a parameter to **post data** , you can create new collections.

### BSON Strings

Many parameters in this app, like **data** and **filter** expect a deserializable BSON string. In
respects to this app, BSON is a superset of JSON, so any valid JSON will be properly deserialized.
However, BSON can also deserialize many other types. For example, MongoDB uses an ObjectID type by
default for the "\_id" field. In order to use this, like to create a filter, the BSON string will
look like `     {"_id": {"$oid":"5a345190f059c57581d754f0"}}    ` . If you can install the
appropriate python modules (i.e. pymongo) then you can serialize python dictionaries to the
appropriate string in your playbook code. If that approach isn't possible, the result data from
**get data** will contain the appropriate representations, as well, which can be used as reference
for future actions.

### Make Request

MongoDB has no HTTP API, so **make request** runs a
[database command](https://www.mongodb.com/docs/manual/reference/command/) on the asset's database
instead of sending an HTTP request:

- **endpoint**: the command name, for example `count`, `find`, `aggregate`, `distinct` or
  `dbStats`.
- **body**: the rest of the command as a BSON string (MongoDB Extended JSON, see BSON Strings above), for
  example `{"count": "mycollection", "query": {"status": "open"}}` or
  `{"aggregate": "mycollection", "pipeline": [{"$match": {"status": "open"}}], "cursor": {}}`
  (aggregate needs `cursor`). The command's own value (`"mycollection"` here) defaults to `1`
  when left out, so `dbStats` needs no body.
- **http_method**: `GET` runs only read-only commands: find, aggregate (without `$out` or
  `$merge`), count, distinct, listCollections, listIndexes, dbStats, collStats, ping, buildInfo,
  hello, connectionStatus and serverStatus. `POST` runs any command the asset's MongoDB user is
  allowed to run, including commands that change or delete data.
- **timeout**: a time limit for the command, in seconds. When blank, the asset's settings apply.
- **headers** and **query_parameters** are not used and fail the action when set. **verify_ssl**
  is not used; TLS is set on the asset.

The server's reply is returned in **response_body** as MongoDB Extended JSON, and **status_code**
is 200. A command the server rejects fails the action with the server's message, and so does a
write whose reply lists `writeErrors` or a `writeConcernError` (for example an insert with a
duplicate `_id`), or a `bulkWrite` whose reply counts failed operations in `nErrors`. GET reads follow the read preference set on the asset. A `find` or `aggregate`
reply holds only the first batch of results (up to 101 documents by default); use **get data** to
read a whole collection.

POST can run any command the asset's MongoDB user is allowed to run, including commands that
drop collections or manage users, so give the asset a MongoDB user with only the roles your
playbooks need.

## PyMongo

This app uses the PyMongo module, written by Bernie Hackett and is licensed under the Apache
Software License, Version 2.0, Copyright (2021) The Apache Software Foundation
(http://www.apache.org/).

### Configuration variables

This table lists the configuration variables required to operate MongoDB. These variables are specified when configuring a MongoDB asset in Splunk SOAR.

VARIABLE | REQUIRED | TYPE | DESCRIPTION
-------- | -------- | ---- | -----------
**host** | required | string | Host, Including Port Number |
**database** | required | string | Database |
**username** | optional | string | Username |
**password** | optional | password | Password |
**auth_fields** | optional | string | JSON String for Other Authentication Fields |

### Supported Actions

[test connectivity](#action-test-connectivity) - Validate the asset configuration for connectivity using supplied configuration <br>
[post data](#action-post-data) - Add data to the database <br>
[get data](#action-get-data) - Get data from the database <br>
[update data](#action-update-data) - Update documents which match a given filter <br>
[delete data](#action-delete-data) - Delete documents which match a given filter <br>
[list tables](#action-list-tables) - List all the collections in the database <br>
[make request](#action-make-request) - Run a MongoDB database command on the asset's database. GET runs read-only commands; POST runs any command.

## action: 'test connectivity'

Validate the asset configuration for connectivity using supplied configuration

Type: **test** <br>
Read only: **True**

Basic test for app.

#### Action Parameters

No parameters are required for this action

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

## action: 'post data'

Add data to the database

Type: **generic** <br>
Read only: **False**

#### Action Parameters

PARAMETER | REQUIRED | DESCRIPTION | TYPE | CONTAINS
--------- | -------- | ----------- | ---- | --------
**collection** | required | Collection | string | `mongodb collection` |
**data** | required | Data to add, as a JSON string | string | |

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
action_result.parameter.collection | string | `mongodb collection` | |
action_result.parameter.data | string | | |
action_result.data.\*.\_id | string | | 5a345b47f059c578423564b4 1 |
action_result.data.\*.\_id.$oid | string | | 5a345b47f059c578423564b4 |
action_result.data.\*.status | string | | success |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

## action: 'get data'

Get data from the database

Type: **investigate** <br>
Read only: **True**

By leaving the <b>filter</b> parameter blank, all documents in the collection will be returned.

#### Action Parameters

PARAMETER | REQUIRED | DESCRIPTION | TYPE | CONTAINS
--------- | -------- | ----------- | ---- | --------
**collection** | required | Collection | string | `mongodb collection` |
**filter** | optional | Filter for documents | string | |

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
action_result.parameter.collection | string | `mongodb collection` | |
action_result.parameter.filter | string | | |
action_result.data.\*.\_id | string | | 5a345b47f059c578423564b4 |
action_result.data.\*.\_id.$oid | string | | 5a345b47f059c578423564b4 |
action_result.summary.total_records | numeric | | 1 |
action_result.summary.message | string | | Successfully got data |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

## action: 'update data'

Update documents which match a given filter

Type: **generic** <br>
Read only: **False**

All documents which match the <b>filter</b> parameter will be updated.

#### Action Parameters

PARAMETER | REQUIRED | DESCRIPTION | TYPE | CONTAINS
--------- | -------- | ----------- | ---- | --------
**collection** | required | Collection | string | `mongodb collection` |
**filter** | required | Update all documents matching this filter | string | |
**update** | required | The updates to apply | string | |

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
action_result.parameter.collection | string | `mongodb collection` | |
action_result.parameter.filter | string | | |
action_result.parameter.update | string | | |
action_result.data.\*.message | string | | Successfully updated data |
action_result.data.\*.modified_count | numeric | | 1 |
action_result.summary.modified_count | numeric | | 1 |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

## action: 'delete data'

Delete documents which match a given filter

Type: **generic** <br>
Read only: **False**

All documents which match the <b>filter</b> parameter will be deleted.

#### Action Parameters

PARAMETER | REQUIRED | DESCRIPTION | TYPE | CONTAINS
--------- | -------- | ----------- | ---- | --------
**collection** | required | Collection | string | `mongodb collection` |
**filter** | required | Delete all documents matching this filter | string | |

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
action_result.parameter.collection | string | `mongodb collection` | |
action_result.parameter.filter | string | | |
action_result.data.\*.message | string | | Successfully deleted data |
action_result.data.\*.deleted_count | numeric | | 1 |
action_result.summary.deleted_count | numeric | | 1 |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

## action: 'list tables'

List all the collections in the database

Type: **investigate** <br>
Read only: **True**

#### Action Parameters

No parameters are required for this action

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
action_result.data.\*.collection | string | `mongodb collection` | testcollect |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

## action: 'make request'

Run a MongoDB database command on the asset's database. GET runs read-only commands; POST runs any command.

Type: **generic** <br>
Read only: **False**

'make request' action for the app. Used to handle arbitrary HTTP requests with the app's asset

#### Action Parameters

PARAMETER | REQUIRED | DESCRIPTION | TYPE | CONTAINS
--------- | -------- | ----------- | ---- | --------
**http_method** | required | GET runs a read-only command (find, aggregate without $out or $merge, count, distinct, listCollections, listIndexes, dbStats, collStats, ping, buildInfo, hello, connectionStatus, serverStatus). POST runs any command the asset's MongoDB user is allowed to run. | string | |
**endpoint** | required | MongoDB database command to run on the asset's database, for example 'count', 'find', 'aggregate', 'distinct' or 'dbStats'. | string | |
**headers** | optional | Not used for MongoDB commands. Setting it fails the action. | string | |
**query_parameters** | optional | Not used for MongoDB commands. Setting it fails the action. | string | |
**body** | optional | The rest of the command, as a MongoDB Extended JSON object, for example {"count": "mycollection", "query": {"status": "open"}} or {"aggregate": "mycollection", "pipeline": [...], "cursor": {}} (aggregate needs cursor). The command's own value (here "mycollection") defaults to 1 when left out. | string | |
**timeout** | optional | Time limit for the command, in seconds. Leave blank to use the asset's settings. | numeric | |
**verify_ssl** | optional | Not used for MongoDB commands. TLS is set on the asset, in the Host or in the JSON String for Other Authentication Fields. | boolean | |

#### Action Output

DATA PATH | TYPE | CONTAINS | EXAMPLE VALUES
--------- | ---- | -------- | --------------
action_result.status | string | | success failure |
action_result.message | string | | |
action_result.parameter.http_method | string | | |
action_result.parameter.endpoint | string | | |
action_result.parameter.headers | string | | |
action_result.parameter.query_parameters | string | | |
action_result.parameter.body | string | | |
action_result.parameter.timeout | numeric | | |
action_result.parameter.verify_ssl | boolean | | |
action_result.data.\*.status_code | numeric | | 200 404 500 |
action_result.data.\*.response_body | string | | {"key": "value"} |
summary.total_objects | numeric | | 1 |
summary.total_objects_successful | numeric | | 1 |

______________________________________________________________________

Auto-generated Splunk SOAR Connector documentation.

Copyright 2026 Splunk Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing,
software distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and limitations under the License.
