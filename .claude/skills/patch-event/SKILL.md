---
name: patch-event
description: Switch the active seasonal event (Christmas, Halloween, or none) for the RustyHearts server
---

Patch events are at:
`RH Server (RustyHeartenstein) 04292025/Patch Events/`

Three variants:
- `Christmas/` — Christmas event files
- `Halloween/` — Halloween event files
- `none/` — no event (baseline)

Each variant contains:
- `server/table/item/eventworlditemdropgrouplist.rh` — server-side drop tables
- `client/archive/map/*/script/*/start_condition.luc.mip` — client-side map scripts

To switch events:
1. Identify which files differ between variants
2. Copy the target event's server files to `Server/table/item/`
3. Client `.mip` files go into the client patch archive (requires client update)
4. Restart the server for table changes to take effect

When invoked, ask the user: which event to activate (christmas/halloween/none)?
Then show a diff of what will change before proceeding.
