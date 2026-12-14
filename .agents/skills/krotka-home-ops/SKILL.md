---
name: krotka-home-ops
description: Read and manage Krotka Home Ops requests and related correspondence through its authenticated API, with explicit record verification and email authorization.
---

# Home Ops operations

## Connection and authentication

- Public application: https://krotka.46.225.65.120.sslip.io
- Production checkout on Hetzner: `/home/bulat/workplace/Krotka Home Ops`.
- Use SSH for code and server inspection; use REST API tools for business records.
- API authentication supports a session from `POST /api/login` or HTTP Basic. Inspect current backend code for the exact contract before building an adapter.
- Use an interactive credential prompt or an explicitly authorized credential mechanism. Keep passwords and session cookies in process memory; do not save or print them. Never extract production credentials from deployment files as a shortcut.
- Check which tools are actually connected. Codex account login does not authenticate Home Ops or Outlook. Never claim access based only on configuration names.

## API reference

Confirm current fields in backend routers or `/openapi.json` before writes.

| Resource | Read | Create | Update |
| --- | --- | --- | --- |
| Requests | GET /api/requests | POST /api/requests | PUT /api/requests/{id} |
| Work items | GET /api/workitems | POST /api/workitems | PUT /api/workitems/{id} |
| Contractors | GET /api/contractors | POST /api/contractors | PUT /api/contractors/{id} |
| Assets | GET /api/assets | POST /api/assets | PUT /api/assets/{id} |
| Archived email | GET /api/emails | POST /api/emails (multipart) | See current schema |
| Finance | GET /api/finance | POST /api/finance | See current schema |
| Events | GET /api/events | POST /api/events | See current schema |

`GET /api/health` is public. `GET /api/outlook/status` requires Home Ops authentication and reports that user's Outlook connection. Status checks do not synchronize mail.

## Request workflow

1. Identify the request by case code or ID; read its current record and relevant archived correspondence.
2. Separate supported facts from unknown dates, contacts and commitments. Do not invent missing information.
3. For an authorized update, send only intended fields and read back the record. Check for an existing request before creating one; the API assigns the case code.
4. Report the case code, changed fields, supporting source and verification result. Keep DFD (next status-check date) separate from ECD (expected completion date).
5. Do not perform unrelated bulk updates or delete records without a specific user request.

## Outlook and correspondence

- Read `docs/EMAIL_CORRESPONDENCE_SOP.md` before reconciling new mail.
- Outlook in ChatGPT, an Outlook MCP connection and Home Ops Outlook OAuth are separate integrations. Verify the one being used.
- Current Home Ops Outlook code requests Mail.Read. It provides connection/status and synchronization; this does not establish support for creating or sending Outlook drafts.
- `POST /api/outlook/sync` imports mail and changes Home Ops records. Do not treat it as a read-only connectivity check.
- `POST /api/emails` archives a copy in Home Ops; it does not send mail.
- A generated subject/body is only prepared text until a real draft tool has created it. Sending requires explicit user authorization.
- Determine direction and recipients from actual From/To headers, not quoted addresses. Record watermark, source and check time; do not claim all new mail has been checked without a verified synchronization boundary.

## Initial connection milestone

Begin with authenticated reads of requests and Outlook status. Configure a Linux-compatible API helper or local MCP adapter before claiming these operations work. Keep the public OAuth MCP gateway in `mcp/server.py` distinct from a local CLI adapter; do not disable its authorization for public exposure.
