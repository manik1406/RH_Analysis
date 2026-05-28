---
name: lua-edit
description: Work with Rusty Hearts game server Lua scripts for stage/game logic
---

Lua scripts are at:
`RH Server (RustyHeartenstein) 04292025/Server/Lua/`

Files:
- `init.lua` — server initialization
- `gamerule.lua` — core game rules
- `lobby.lua` — lobby/character select logic
- `help_function.lua` / `help_function_server.lua` — shared utility functions
- `stage01.lua`, `stage02.lua`, `stage03.lua` — dungeon stage logic
- `corridor01.lua` — corridor dungeon logic
- `char_select.lua` — character selection screen
- `table_room01.lua` — table room logic
- `test_stage.lua` — test/debug stage

**Important**: Scripts use CRLF line endings. Preserve when editing.

**Lua Compiler** is at: `RH Server (RustyHeartenstein) 04292025/Lua Compiler/`
- `luac` — compile .lua to bytecode
- `unluac` — decompile bytecode back to Lua

When asked to edit a Lua script:
1. Read the file first to understand existing patterns
2. Make targeted edits preserving the existing style
3. Note that changes take effect on server restart
4. Patch Events (Christmas/Halloween) may override some scripts — check `Patch Events/` if behavior differs
