---
name: api-doc
description: Generate API documentation from Express route files in the RustyHearts API
---

Read all files under:
- `RH Server (RustyHeartenstein) 04292025/RustyHearts-API-1.3.0/src/routes/`
- `RH Server (RustyHeartenstein) 04292025/RustyHearts-API-1.3.0/src/app.js`

For each route file, extract:
- HTTP method and path
- Middleware applied (auth, rate limit, validation)
- Request body schema (from joi validators if present)
- Response format
- Purpose of the endpoint

Output two files:
1. `RH Server (RustyHeartenstein) 04292025/RustyHearts-API-1.3.0/docs/API.md` — human-readable markdown with all routes grouped by category (auth, launcher, billing, gateway, etc.)
2. `RH Server (RustyHeartenstein) 04292025/RustyHearts-API-1.3.0/docs/openapi.yaml` — OpenAPI 3.0 spec

Note: This API serves a game launcher. Routes under `launcher/` handle login, registration, password reset, email verification. `authJpn/authUsa` handle region-specific auth. `billingJpn/billingUsa` handle in-game currency.
