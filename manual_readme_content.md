This app will ignore the HTTP_PROXY and HTTPS_PROXY environment variables, as it does not use HTTP
to connect to the database.

### Supported MongoDB Versions

This app uses PyMongo 4.20, which supports MongoDB server 4.4 and later.

### Connecting

The **host** can be a host name with a port (for example `mongodb.example.com:27017`) or a MongoDB
connection string (for example `mongodb://mongodb.example.com:27017/?authSource=admin`). The
**host** and **auth_fields** are not stored encrypted, so the app refuses a password in them: put
the password in the **password** field. A username in the connection string is used when the
**username** field is blank. **auth_fields** takes a JSON object of other PyMongo client options,
for example `{"authSource": "admin", "tls": true}`. With a write concern of `w=0` (for example
`{"w": 0}`), MongoDB confirms no writes, so post data, update data and delete data report no
counts.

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

### Run Command

**run command** runs a
[database command](https://www.mongodb.com/docs/manual/reference/command/) on the asset's database,
the same as `db.runCommand()` in the MongoDB shell:

- **command**: the whole command as a BSON string (MongoDB Extended JSON, see BSON Strings above).
  Its first key is the command name, for example `{"ping": 1}`, `{"dbStats": 1}`,
  `{"count": "mycollection", "query": {"status": "open"}}` or
  `{"aggregate": "mycollection", "pipeline": [{"$match": {"status": "open"}}], "cursor": {}}`
  (aggregate needs `cursor`).
- **allow_writes**: when unchecked (the default), only read-only commands run: find, aggregate
  (without `$out` or `$merge`), count, distinct, listCollections, listIndexes, dbStats, collStats,
  ping, buildInfo, hello, connectionStatus and serverStatus. When checked, any command the asset's
  MongoDB user is allowed to run can run, including commands that change or delete data.
- **timeout**: a time limit for the command, in seconds. When blank, the asset's settings apply.

The server's reply is stored in **response** as MongoDB Extended JSON, so playbooks can read its
fields, for example `action_result.data.*.response.n` for a count or
`action_result.data.*.response.cursor.firstBatch` for a find. The fields MongoDB adds to replies for its own use
(`$clusterTime`, `operationTime`, and `opTime` and `electionId` on a replica set) are left out. A command the server rejects fails
the action with the server's message, and so does a write whose reply lists `writeErrors` or a
`writeConcernError` (for example an insert with a duplicate `_id`). Read-only commands follow the read preference set on the
asset; with **allow_writes** checked, commands run on the primary. A reply with a cursor holds only
the first batch of results: up to 101 documents for `find` and `aggregate` by default, and for
`listCollections` and `listIndexes` all of them unless the command sets `cursor.batchSize`. When
more results were available, the action message says so; the app closes the cursor, so
`response.cursor.id` is 0. Use **get data** to read a whole collection. When a write fails, the server's reply (for example `n`
and `writeErrors`) is still stored in **response**.

With **allow_writes** checked, a command can drop collections or manage users, so give the asset a
MongoDB user with only the roles your playbooks need. The command is stored with the action run,
like every action parameter, so a command with a password (the `pwd` of `createUser` or
`updateUser`) is not run; create or change MongoDB users outside SOAR.

### Make Request

The SDK **make request** action runs the same MongoDB database command as **run command**. Set
**HTTP method** to `POST` and **endpoint** to `/run_command`. Put a JSON object in **body** with only
the run command parameters, for example:

```json
{"command":"{\"ping\":1}","allow_writes":false,"timeout":10}
```

**command** is required. **allow_writes** and **timeout** are optional and use the same behavior as
in **run command**. Any other body property is rejected. The response body contains the run command
output as JSON. Other make request parameters, such as headers or query parameters, are rejected.

## PyMongo

This app uses the PyMongo module, written by Bernie Hackett and is licensed under the Apache
Software License, Version 2.0, Copyright (2021) The Apache Software Foundation
(http://www.apache.org/).
