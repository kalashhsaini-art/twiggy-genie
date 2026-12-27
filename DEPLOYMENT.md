# Public deployment (Fly.io)

The API/UI and MCP service run in the same Docker machine and share a persistent SQLite volume. The API is exposed on HTTPS port 443; MCP is exposed on HTTPS port 8004 and retains the `/mcp` path.

## One-time setup

1. Install the Fly CLI and sign in to your Fly.io account.
2. Create the app if it does not exist: `fly apps create twiggy-genie`.
3. Create the persistent volume in the configured Mumbai region: `fly volumes create twiggy_data --region bom --size 1`.
4. If using a hosted model, add the provider key as a secret: `fly secrets set TWIGGY_LLM_API_KEY=YOUR_PROVIDER_KEY`. Optional settings are `TWIGGY_LLM_BASE_URL` and `TWIGGY_LLM_MODEL`.
5. Deploy from the repository root: `fly deploy`.

The intended API URL is `https://twiggy-genie.fly.dev`; the MCP URL is `https://twiggy-genie.fly.dev:8004/mcp`. Verify both from a signed-out/private browser session. Keep `TWIGGY_DISABLE_EVAL_TOKEN=1` in production.

The browser requests geolocation only after the user presses the optional location button. Coordinates stay in page memory and are sent only with the order-placement request; they are not saved in the browser profile. Without coordinates, ordering still works and the response states that the ETA excludes travel time.

## Important

Fly.io account authentication, billing/usage limits, volume creation, and secret entry are account-owner actions. A repository change does not mean the app has been deployed. Do not commit API keys or tokens. Keep the SQLite volume attached to the running machine.