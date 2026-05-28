# RustyHearts Analysis

Analysis notes, findings, and working artifacts for the RustyHearts private server project.

## Project Structure

```
RH Original Files/
├── RH Client (RustyHeartenstein) 04292025/
│   └── gameclient/          # Game client binary + .pck archives
├── RH Server (RustyHeartenstein) 04292025/
│   ├── DB Backup/           # MSSQL .sql dumps + .bak files
│   ├── Database/            # .mdf/.ldf live database files
│   ├── GMTOOL/              # Classic ASP game master admin panel
│   ├── Lua Compiler/        # luac + unluac tools
│   ├── Patch Events/        # Christmas / Halloween / none event files
│   ├── RustyHearts-API-1.3.0/  # Node.js Express REST API (source)
│   └── Server/              # Game server executables + data
│       ├── Lua/             # Game server Lua scripts
│       ├── table/           # 2700+ encrypted .rh game data tables
│       └── [server .exe files]
└── Toolkit/                 # RustyHearts Toolkit (table editor etc.)
```

## Databases

| Database | Purpose |
|---|---|
| RustyHearts | Main game (characters, items, world) |
| RustyHearts_Account | Player accounts |
| RustyHearts_Auth | Authentication + sessions |
| RustyHearts_Log | Server event logs |
| GMRustyHearts | Game master data |

## Key File Types

| Extension | Type | Editable |
|---|---|---|
| `.lua` | Lua server scripts | Yes (text) |
| `.asp` | Classic ASP (GMTOOL) | Yes (text) |
| `.sql` | MSSQL dumps/procedures | Yes (text) |
| `.js` | Node.js API source | Yes (text) |
| `.rh` | Encrypted game tables | No (binary — use Toolkit) |
| `.mip` | Encrypted client patches | No (binary) |
| `.luc` | Compiled Lua bytecode | No (binary — use unluac) |
| `.pck` | Game client archives | No (binary) |
| `.exe/.dll` | Server executables | No (binary) |

## Analysis Sections

- [api/](api/) — REST API analysis
- [database/](database/) — Database schema and procedure notes
- [server/](server/) — Game server configuration and logic
- [gmtool/](gmtool/) — GM admin panel notes
- [security/](security/) — Security findings
