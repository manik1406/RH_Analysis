---
name: db-query
description: Explore and document the RustyHearts MSSQL database schema from SQL backup files
---

The project has 5 MSSQL databases with SQL backups at:
`RH Server (RustyHeartenstein) 04292025/DB Backup/`

- `RustyHearts.sql` — main game database (characters, items, etc.)
- `RustyHearts_Account.sql` — account/user data
- `RustyHearts_Auth.sql` — authentication tables + stored procedures
- `RustyHearts_Log.sql` — server logs
- `GMRustyHearts.sql` — game master database

When invoked, the user will specify which database and what they want to know. Options:
- `schema <db>` — list all tables and columns
- `procs <db>` — list all stored procedures with their parameters
- `find <keyword>` — search across all SQL files for tables/procs containing keyword
- `explain <table>` — describe what a table is used for based on its schema

Read the relevant SQL backup file and answer the query. Cross-reference with the API services at `src/services/accountDBService.js` and `src/services/authDBService.js` for context on how the data is used.
