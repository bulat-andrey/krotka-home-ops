# Home Ops in Codex CLI on Linux

The local stdio adapter runs separately from the public OAuth gateway. No public port or production deployment is needed.

## Installed on Hetzner

- Checkout: `/home/bulat/workplace/krotka-home-ops-mcp`, branch `codex/chatgpt-mcp`.
- Dependencies: `~/.local/share/krotka-codex/venv`, Python 3.11.
- Launcher: `~/.local/bin/home-ops-codex`.
- User Codex config registers home_ops with the isolated Python interpreter and `scripts/home_ops_cli.py --serve`.

## Sign in

Exit Codex, then run `home-ops-codex` in an interactive SSH terminal. Enter your existing Home Ops web username and password. The password is hidden. The launcher obtains a session cookie and passes it in memory to Codex and its MCP child. Nothing saves the password/cookie to config, history or this repository. Same-user processes can read the process environment; use the trusted bulat account. Exiting discards local credentials, but does not revoke the server cookie before expiry.

Read-only is the default. `home-ops-codex --allow-writes` also exposes draft request creation, request updates and Outlook import. Writes still require a user request. No delete, send or generic HTTP tools exist in this adapter. Separately installed Codex tools have their own permissions.

If Codex asks whether to trust this project, review the checkout and approve it yourself. In Codex run `/mcp`, then ask: `Use home_ops.connection_status, then list five requests. Do not change anything.` Archived email tools do not fetch live Outlook mail.

A bare `codex` launch has no Home Ops session; its home_ops MCP will report that the launcher is required. Re-run the launcher if the session expires or the process restarts. Login will consume one server session but does not edit business records.

## Outlook

The launcher prints configured/connected flags for the Home Ops user. Sign into the Home Ops web app with the SAME user and use Mail > Connect Outlook to complete Microsoft consent. Do not paste credentials or OAuth tokens into Codex.

If configured=false, an application registration and server-side Outlook settings must first be provisioned separately: client ID, secret, tenant/account type, redirect URI and token encryption configuration. The exact callback is `https://krotka.46.225.65.120.sslip.io/api/outlook/callback`. Existing backend authorization requests delegated Mail.Read and offline access. Do not change production deployment configuration as part of local adapter setup.

If configured=true and connected=false, connect the mailbox in the web app. If both are true, check connection_status in Codex. connected=true alone does not prove token refresh works. To import new mail, explicitly request it in a write-enabled session; sync changes Home Ops records. Read `docs/EMAIL_CORRESPONDENCE_SOP.md`. After an error check cursors before retrying because some changes may already exist.

The existing Outlook integration supports reading/importing mail, not creating Outlook drafts or sending. prepare_request_email returns prepared subject/body text only. Review and send through Outlook yourself.

## Reproduce installation

Install `scripts/home_ops_cli_requirements.txt` into an isolated Python 3.11 venv. Use `codex mcp add home_ops -- <venv-python> <absolute-script-path> --serve` to register the adapter. Create a private launcher executing that Python and script without --serve. Keep host paths in user config. Authentication is always interactive and credentials never go into the config.
