**Unreleased**

* Migrated MongoDB to the Splunk SOAR SDK app layout
* Added a make request action that runs a MongoDB database command on the asset's database: endpoint is the command name and body the rest of the command; GET runs only read-only commands, POST runs any command
* Raised the minimum supported Splunk SOAR version to 7.0.0
* Removed Python 3.9 support; the app now supports Python 3.13 and 3.15
* Updated pymongo to 4.20.2, which supports MongoDB server 4.4 and later (pymongo 4.14.0 supported 4.2 and later)
* A username and password written in a mongodb:// Host are now used when the Username and Password fields are blank; before, the app dropped them and connected without logging in
* Server errors in get data and list tables, and when checking that a collection exists, now fail the action with a message instead of an unhandled error
* post data: each new-document row now also stores action_result.data.\*.status ("success"), which the Status column reads; a failed post data stores no row, as before
* update data and delete data: each run now stores one row with the message and the modified or deleted count (action_result.data.\*.message, .modified_count and .deleted_count), which the table columns read; action_result.message and the summary are unchanged
* update data and delete data: a failed run shows the error in the Message column, and every failed action keeps its parameters
* get data: the widget shows nested values as JSON, for example {"$oid": "..."}, which can be pasted into a filter
* get data: action_result.summary.total_records and action_result.summary.message are now listed as datapaths
* The update data widget no longer sets its own title and size
