**Unreleased**

* Migrated MongoDB to the Splunk SOAR SDK app layout
* Added a run mongo command action that runs a MongoDB database command on the asset's database
* Raised the minimum supported Splunk SOAR version to 7.0.0
* Removed Python 3.9 support; the app now supports Python 3.13 and 3.15
* Updated pymongo to 4.20.2, which needs MongoDB server 4.4 or later
* A username and password in a mongodb:// Host are now used when the Username and Password fields are blank
* Server errors in get data and list tables now fail the action with a message
