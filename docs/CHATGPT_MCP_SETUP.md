# ChatGPT MCP for Home Ops

This optional service exposes a small, authenticated subset of the existing Home Ops API to ChatGPT. It does not expose SQLite and does not send email.

## Prerequisites

- A ChatGPT workspace/account that can create custom MCP apps. Current OpenAI guidance says this is configured on the web and availability depends on plan and workspace permissions.
- An OAuth 2.0 / OIDC provider that can issue access tokens for the Home Ops MCP API. Microsoft Entra can be used if the tenant/app registration can expose delegated API scopes.
- A dedicated Home Ops user with role `mcp`. This role is restricted in `backend/auth.py` to only the request and email routes needed by the MCP tools.

## OAuth app settings

Register an API in the identity provider and expose two delegated scopes:

- `Krotka.Read`
- `Krotka.Write`

For Entra, configure the issuer, API audience, and JWKS URL in the server's private `.env` file. Do not put credentials in this document or commit them. Configure the ChatGPT OAuth client in ChatGPT web using the provider's client ID and secret, plus the redirect URI shown by the ChatGPT setup screen. Limit consent to the intended user(s).

The server validates issuer, signature, audience, expiry, and the `Krotka.Read` scope. Mutating tools also require `Krotka.Write`. OAuth tokens are never logged by this service.

## Home Ops account

Create a dedicated user with role `mcp` through the authenticated admin API, then set its username and password as `KROTKA_MCP_USERNAME` and `KROTKA_MCP_PASSWORD` in the private `.env` file. The API rejects that account on routes outside the MCP allowlist. Do not reuse the primary admin account.

## ChatGPT connection

After the MCP endpoint is deployed, create a custom MCP app from ChatGPT web and use:

- Server URL: `https://krotka.46.225.65.120.sslip.io/mcp`
- Authentication: OAuth using the configured identity provider
- Read and write scopes: `Krotka.Read Krotka.Write`

Install the app in ChatGPT and test reading a request before enabling any write actions. Confirm whether the connected app is available in the ChatGPT Android app; OpenAI currently documents custom MCP setup on web, so a mobile-browser workflow may be needed.

## Exposed tools

- Read requests and their archived emails.
- Generate a request email subject/body for review.
- Create a request in draft status.
- Update a request's status, summary, next action, or dates.
- Archive an incoming or outgoing email copy in Home Ops.

There is no delete-request tool and no send-email tool. Archiving only stores a copy.

## Deployment

Do not enable the `mcp` Compose profile until all OAuth and dedicated-user values are set in `.env`. Then validate the config and deploy the app, MCP sidecar and Caddy together. The sidecar has no host-published port; it is reachable through Caddy over HTTPS only.
