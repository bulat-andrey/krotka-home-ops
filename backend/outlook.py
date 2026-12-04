import base64
import hashlib
import html.parser
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse

from auth import verify_auth
from database import get_db


router = APIRouter(prefix="/api/outlook", dependencies=[Depends(verify_auth)])
CALLBACK_PATH = "/api/outlook/callback"
GRAPH_ROOT = "https://graph.microsoft.com/v1.0"
CASE_RE = re.compile(r"\b([A-Z]{2,8}-\d{4}-\d{4,6})\b", re.IGNORECASE)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _tenant() -> str:
    return _env("OUTLOOK_TENANT", "consumers")


def _client_id() -> str:
    return _env("OUTLOOK_CLIENT_ID")


def _client_secret() -> str:
    return _env("OUTLOOK_CLIENT_SECRET")


def _redirect_uri() -> str:
    return _env("OUTLOOK_REDIRECT_URI")


def _folder_name() -> str:
    return _env("OUTLOOK_FOLDER", "_WM_Krotka12")


def _configured() -> bool:
    return bool(_client_id() and _client_secret() and _redirect_uri())


def _token_cipher() -> Fernet:
    configured_key = _env("OUTLOOK_TOKEN_KEY")
    if configured_key:
        return Fernet(configured_key.encode("ascii"))
    # Stable fallback for the single-household deployment. A dedicated key is
    # still recommended when the deployment is moved to another host.
    seed = _env("SESSION_SECRET", _env("AUTH_PASSWORD", "changeme"))
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest()))


def _protect(value: str | None) -> str | None:
    return _token_cipher().encrypt(value.encode()).decode() if value else None


def _unprotect(value: str | None) -> str | None:
    return _token_cipher().decrypt(value.encode()).decode() if value else None


def _connection(user_id: int):
    db = get_db()
    try:
        row = db.execute("SELECT * FROM outlook_connections WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        db.close()


def _save_connection(token: dict, user_id: int, email: str, folder_name: str):
    expires_in = int(token.get("expires_in", 3600))
    db = get_db()
    try:
        db.execute(
            """INSERT INTO outlook_connections (user_id, email, folder_name, access_token, refresh_token, expires_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 email = excluded.email,
                 folder_name = excluded.folder_name,
                 access_token = excluded.access_token,
                 refresh_token = COALESCE(excluded.refresh_token, outlook_connections.refresh_token),
                 expires_at = excluded.expires_at,
                 updated_at = CURRENT_TIMESTAMP""",
            (
                user_id,
                email,
                folder_name,
                _protect(token.get("access_token")),
                _protect(token.get("refresh_token")),
                int(time.time()) + expires_in,
            ),
        )
        db.commit()
    finally:
        db.close()


def _auth_endpoint(suffix: str) -> str:
    return f"https://login.microsoftonline.com/{_tenant()}/oauth2/v2.0/{suffix}"


def _scope() -> str:
    return "openid profile offline_access Mail.Read"


async def _access_token(user_id: int) -> str:
    connection = _connection(user_id)
    if not connection:
        raise HTTPException(status_code=400, detail="Outlook is not connected")
    if connection.get("expires_at", 0) > int(time.time()) + 60:
        return _unprotect(connection["access_token"])
    refresh_token = _unprotect(connection.get("refresh_token"))
    if not refresh_token:
        raise HTTPException(status_code=400, detail="Outlook authorization has expired; connect again")
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            _auth_endpoint("token"),
            data={
                "client_id": _client_id(),
                "client_secret": _client_secret(),
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "redirect_uri": _redirect_uri(),
                "scope": _scope(),
            },
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Unable to refresh Outlook authorization")
    token = response.json()
    _save_connection(token, user_id, connection["email"], connection["folder_name"])
    return token["access_token"]


async def _graph_get(user_id: int, path: str, params: dict | None = None):
    token = await _access_token(user_id)
    url = path if path.startswith("https://") else f"{GRAPH_ROOT}{path}"
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Outlook request failed ({response.status_code})")
    return response.json()


class _TextExtractor(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data: str):
        self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


def _body_text(message: dict) -> str:
    body = message.get("body") or {}
    content = body.get("content") or message.get("bodyPreview") or ""
    if body.get("contentType") == "html":
        parser = _TextExtractor()
        parser.feed(content)
        return parser.text()
    return content.strip()


def _email_address(value: dict | None) -> str:
    return ((value or {}).get("emailAddress") or {}).get("address", "").lower()


async def _find_folder_id(user_id: int, name: str) -> str | None:
    data = await _graph_get(user_id, "/me/mailFolders", {"$filter": f"displayName eq '{name.replace(chr(39), chr(39) * 2)}'"})
    rows = data.get("value", [])
    return rows[0]["id"] if rows else None


async def _messages(user_id: int, folder_id: str, since: str | None = None) -> list[dict]:
    params = {
        "$select": "id,subject,body,bodyPreview,from,toRecipients,ccRecipients,receivedDateTime,sentDateTime,internetMessageId,conversationId,webLink,hasAttachments,inReplyTo",
        "$orderby": "receivedDateTime asc",
        "$top": "100",
    }
    if since:
        params["$filter"] = f"receivedDateTime ge {since}"
    url = f"{GRAPH_ROOT}/me/mailFolders/{folder_id}/messages"
    messages = []
    while url:
        data = await _graph_get(user_id, url, params)
        messages.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
        params = None
    return messages

def _case_code(subject: str | None) -> str | None:
    match = CASE_RE.search(subject or "")
    return match.group(1).upper() if match else None


async def sync_mail(user_id: int) -> dict:
    if not _configured():
        raise HTTPException(
            status_code=400,
            detail="Outlook integration is not configured. Set OUTLOOK_CLIENT_ID, OUTLOOK_CLIENT_SECRET and OUTLOOK_REDIRECT_URI.",
        )
    connection = _connection(user_id)
    if not connection:
        raise HTTPException(status_code=400, detail="Connect Outlook for this user first")
    folder_name = connection["folder_name"]
    folder_id = await _find_folder_id(user_id, folder_name)
    if not folder_id:
        raise HTTPException(status_code=404, detail=f"Outlook folder not found: {folder_name}")
    sources = [(folder_id, folder_name, "folder")]
    if _env("OUTLOOK_INCLUDE_SENT", "1") == "1":
        sent_id = await _find_folder_id(user_id, "Sent Items")
        if sent_id and sent_id != folder_id:
            sources.append((sent_id, "Sent Items", "sent"))

    db = get_db()
    imported = linked = unlinked = skipped_without_code = 0
    source_results = []
    try:
        for source_id, source_name, source_kind in sources:
            cursor = db.execute(
                "SELECT high_water_received_at FROM outlook_sync_cursors WHERE user_id=? AND folder_id=?",
                (user_id, source_id),
            ).fetchone()
            since = None
            if cursor and cursor["high_water_received_at"]:
                high = datetime.fromisoformat(cursor["high_water_received_at"].replace("Z", "+00:00"))
                since = (high - timedelta(hours=48)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
            messages = await _messages(user_id, source_id, since)
            now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            source_imported = source_linked = source_unlinked = source_skipped = 0
            high_water = cursor["high_water_received_at"] if cursor else None
            high_id = None
            if cursor:
                row = db.execute(
                    "SELECT high_water_message_id FROM outlook_sync_cursors WHERE user_id=? AND folder_id=?",
                    (user_id, source_id),
                ).fetchone()
                high_id = row["high_water_message_id"] if row else None

            for message in messages:
                received_at = message.get("receivedDateTime") or message.get("sentDateTime") or now
                message_id = message.get("id") or ""
                if (not high_water) or (received_at, message_id) > (high_water, high_id or ""):
                    high_water, high_id = received_at, message_id

                subject = message.get("subject") or ""
                body = _body_text(message)
                code = _case_code(subject) or _case_code(body)
                request = None
                if code:
                    request = db.execute(
                        "SELECT id, status FROM requests WHERE UPPER(case_code)=? AND deleted_at IS NULL",
                        (code,),
                    ).fetchone()
                if not request and message.get("conversationId"):
                    request = db.execute(
                        """SELECT r.id, r.status FROM emails e JOIN requests r ON r.id=e.request_id
                           WHERE e.conversation_id=? ORDER BY e.sent_at DESC LIMIT 1""",
                        (message["conversationId"],),
                    ).fetchone()
                if not request and message.get("inReplyTo"):
                    request = db.execute(
                        """SELECT r.id, r.status FROM emails e JOIN requests r ON r.id=e.request_id
                           WHERE e.internet_message_id=? LIMIT 1""",
                        (message["inReplyTo"],),
                    ).fetchone()

                # The project folder is an intentional archive; keep ambiguous items there unlinked.
                # Sent Items are broader, so import only items that can be tied to a request.
                if source_kind == "sent" and not request:
                    source_skipped += 1
                    skipped_without_code += 1
                    continue

                owner = connection["email"].lower()
                sender = _email_address(message.get("from"))
                recipients = [
                    _email_address(x)
                    for x in (message.get("toRecipients", []) + message.get("ccRecipients", []))
                ]
                direction = "outgoing" if source_kind == "sent" or sender == owner or owner not in recipients else "incoming"
                sent_at = message.get("sentDateTime") or message.get("receivedDateTime") or now
                values = (
                    request["id"] if request else None,
                    direction,
                    sender,
                    ", ".join(recipients),
                    subject,
                    body,
                    sent_at,
                    None,
                    "outlook",
                    message_id,
                    message.get("internetMessageId"),
                    message.get("conversationId"),
                    message.get("webLink"),
                )
                existing = db.execute(
                    """SELECT id,request_id FROM emails WHERE provider='outlook'
                       AND (external_id=? OR (? IS NOT NULL AND internet_message_id=?)) LIMIT 1""",
                    (message_id, message.get("internetMessageId"), message.get("internetMessageId")),
                ).fetchone()
                is_new = existing is None
                if existing:
                    db.execute(
                        """UPDATE emails SET request_id=COALESCE(request_id,?), direction=?, sender=?, recipient=?,
                           subject=?, body=?, sent_at=?, internet_message_id=COALESCE(internet_message_id,?),
                           conversation_id=COALESCE(conversation_id,?), web_link=COALESCE(web_link,?)
                           WHERE id=?""",
                        (values[0], *values[1:7], values[10], values[11], values[12], existing["id"]),
                    )
                else:
                    db.execute(
                        """INSERT INTO emails
                           (request_id,direction,sender,recipient,subject,body,sent_at,attachments,provider,
                            external_id,internet_message_id,conversation_id,web_link)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        values,
                    )
                    imported += 1
                    source_imported += 1

                if request:
                    linked += 1
                    source_linked += 1
                    if is_new and direction == "incoming":
                        db.execute(
                            """UPDATE requests SET last_response_at=?,
                               status=CASE WHEN status IN ('draft','sent','waiting') THEN 'answered' ELSE status END
                               WHERE id=?""",
                            (sent_at, request["id"]),
                        )
                    elif is_new and direction == "outgoing":
                        db.execute(
                            """UPDATE requests SET sent_at=COALESCE(sent_at,?),
                               status=CASE WHEN status='draft' THEN 'waiting' ELSE status END WHERE id=?""",
                            (sent_at, request["id"]),
                        )
                else:
                    unlinked += 1
                    source_unlinked += 1

            db.execute(
                """INSERT INTO outlook_sync_cursors
                   (user_id,folder_id,folder_name,source_kind,last_checked_at,high_water_received_at,
                    high_water_message_id,last_imported,last_linked,last_unlinked,last_skipped)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(user_id,folder_id) DO UPDATE SET
                    folder_name=excluded.folder_name,source_kind=excluded.source_kind,
                    last_checked_at=excluded.last_checked_at,
                    high_water_received_at=excluded.high_water_received_at,
                    high_water_message_id=excluded.high_water_message_id,
                    last_imported=excluded.last_imported,last_linked=excluded.last_linked,
                    last_unlinked=excluded.last_unlinked,last_skipped=excluded.last_skipped""",
                (user_id,source_id,source_name,source_kind,now,high_water,high_id,
                 source_imported,source_linked,source_unlinked,source_skipped),
            )
            db.commit()
            source_results.append({
                "folder": source_name,
                "checked_at": now,
                "imported": source_imported,
                "linked": source_linked,
                "unlinked": source_unlinked,
                "skipped": source_skipped,
            })
    finally:
        db.close()
    return {
        "imported": imported,
        "matched": linked,
        "linked": linked,
        "unlinked": unlinked,
        "skipped_without_code": skipped_without_code,
        "sources": source_results,
    }

@router.get("/status")
def outlook_status(user=Depends(verify_auth)):
    connection = _connection(user["id"])
    db = get_db()
    try:
        cursors = [dict(row) for row in db.execute(
            """SELECT folder_name,source_kind,last_checked_at,high_water_received_at,
                      last_imported,last_linked,last_unlinked,last_skipped
               FROM outlook_sync_cursors WHERE user_id=? ORDER BY folder_name""",
            (user["id"],),
        ).fetchall()]
    finally:
        db.close()
    return {
        "configured": _configured(),
        "connected": bool(connection),
        "email": connection["email"] if connection else None,
        "folder": connection["folder_name"] if connection else _folder_name(),
        "gestia_email": _env("GESTIA_EMAIL"),
        "sync_cursors": cursors,
    }


@router.get("/connect")
def connect_outlook(user=Depends(verify_auth), folder: str | None = Query(None)):
    if not _configured():
        raise HTTPException(status_code=400, detail="Outlook integration is not configured on the server")
    state = secrets.token_urlsafe(32)
    db = get_db()
    try:
        db.execute("DELETE FROM outlook_auth_states WHERE created_at < ?", (int(time.time()) - 900,))
        db.execute(
            "INSERT INTO outlook_auth_states (state, user_id, folder_name, created_at) VALUES (?, ?, ?, ?)",
            (state, user["id"], folder or _folder_name(), int(time.time())),
        )
        db.commit()
    finally:
        db.close()
    params = {
        "client_id": _client_id(),
        "response_type": "code",
        "redirect_uri": _redirect_uri(),
        "response_mode": "query",
        "scope": _scope(),
        "state": state,
    }
    return RedirectResponse(f"{_auth_endpoint('authorize')}?{urlencode(params)}")


@router.get("/callback", dependencies=[])
async def outlook_callback(code: str | None = Query(None), state: str | None = Query(None), error: str | None = Query(None)):
    if error:
        raise HTTPException(status_code=400, detail=f"Outlook authorization denied: {error}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing Outlook authorization response")
    db = get_db()
    try:
        row = db.execute("SELECT user_id, folder_name, created_at FROM outlook_auth_states WHERE state = ?", (state,)).fetchone()
        db.execute("DELETE FROM outlook_auth_states WHERE state = ?", (state,))
        db.commit()
    finally:
        db.close()
    if not row or row["created_at"] < int(time.time()) - 900:
        raise HTTPException(status_code=400, detail="Invalid or expired Outlook authorization state")
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            _auth_endpoint("token"),
            data={
                "client_id": _client_id(),
                "client_secret": _client_secret(),
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": _redirect_uri(),
                "scope": _scope(),
            },
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Unable to complete Outlook authorization")
    token = response.json()
    # The mailbox identity is read from Graph after OAuth; users do not need
    # separate OUTLOOK_EMAIL_* environment variables.
    async with httpx.AsyncClient(timeout=30) as client:
        me_response = await client.get(
            f"{GRAPH_ROOT}/me",
            params={"$select": "mail,userPrincipalName"},
            headers={"Authorization": f"Bearer {token['access_token']}"},
        )
    if me_response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Unable to identify the Outlook mailbox")
    me = me_response.json()
    email = (me.get("mail") or me.get("userPrincipalName") or "").lower()
    if not email:
        raise HTTPException(status_code=502, detail="Outlook did not return a mailbox address")
    _save_connection(token, row["user_id"], email, row["folder_name"])
    return RedirectResponse("/")


@router.post("/sync")
async def sync_outlook(user=Depends(verify_auth)):
    return await sync_mail(user["id"])
