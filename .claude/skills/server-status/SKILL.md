---
name: server-status
description: Check status of all RustyHearts server processes (PM2 API + game server executables)
disable-model-invocation: true
---

Check the status of all running RustyHearts server components.

**PM2 API processes:**
```bash
pm2 status
```

**Game server executables** (run from Server/ directory — Windows .exe, check if ports are listening):

| Server | Default port area | Executable |
|---|---|---|
| GameServer | Main game | GameServer_Release_USA_x64.exe |
| DungeonServer | Dungeons | DungeonServer_Release_USA_x64.exe |
| PVPServer | PVP | PVPServer_Release_USA_x64.exe |
| MatchServer | Matchmaking | MatchServer_Release_USA_x64.exe |
| GuildServer | Guilds | GuildServer_Release_USA_x64.exe |
| AuctionServer | Auction | AuctionServer_Release_USA_x64.exe |
| ManagerServer | Server manager | ManagerServer_Release_USA_x64.exe |
| GameGatewayServer | Gateway | GameGatewayServer_Release_x64.exe |
| AgentManager | Agent manager | AgentManager_Release_x64.exe |
| MessageServer | Messages | MessageServer_Release_x64.exe |
| DBCServer | Database connector | DBCServer_Release_x64.exe |
| GMServer | GM tools | GMServer_Release_x64.exe |

**Monitor IDs/IPs:**
- `Server/Monitor_ID.txt`
- `Server/Monitor_IP.txt`
- `Server/Monitor_Port.txt`

When invoked, run `pm2 status` and check server port config files. Report what's running vs. expected.
