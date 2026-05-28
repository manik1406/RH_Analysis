---
name: pm2-manage
description: Start, stop, restart, or check logs for RustyHearts API PM2 processes by region
disable-model-invocation: true
---

PM2 processes for the RustyHearts API (`ecosystem.config.cjs`):

| Process name | Regions | Command args |
|---|---|---|
| `rh-api-all` | USA + JPN + Proxy | `mainApp usaApp jpnApp proxyServer` |
| `rh-api-usa` | USA only | `mainApp usaApp` |
| `rh-api-jpn` | JPN + Proxy | `mainApp jpnApp proxyServer` |

Working directory: `RH Server (RustyHeartenstein) 04292025/RustyHearts-API-1.3.0/`

**Commands:**

Start all regions:
```bash
pm2 start ecosystem.config.cjs --only rh-api-all
```

Start USA only:
```bash
pm2 start ecosystem.config.cjs --only rh-api-usa
```

Start JPN only:
```bash
pm2 start ecosystem.config.cjs --only rh-api-jpn
```

Stop all:
```bash
pm2 stop rh-api-all rh-api-usa rh-api-jpn
```

Restart specific:
```bash
pm2 restart rh-api-all   # or rh-api-usa / rh-api-jpn
```

View logs:
```bash
pm2 logs rh-api-all --lines 100
```

Status overview:
```bash
pm2 status
```

Save process list so it survives reboots:
```bash
pm2 save
```

When invoked, ask the user: start / stop / restart / logs / status — and which region (all/usa/jpn)?
Then output the exact command to run.
