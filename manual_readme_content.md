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
