import json
import os
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile

from auth import verify_auth
from database import get_db

router = APIRouter(prefix="/api/emails", dependencies=[Depends(verify_auth)])

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/data/uploads")
CASE_RE = re.compile(r"\b([A-Z]{2,8}-\d{4}-\d{4,6})\b", re.IGNORECASE)


@router.post("")
async def save_email(
    request_id: int = Form(None),
    direction: str = Form(...),
    sender: str = Form(None),
    recipient: str = Form(None),
    subject: str = Form(None),
    body: str = Form(None),
    sent_at: str = Form(None),
    provider: str = Form(None),
    external_id: str = Form(None),
    internet_message_id: str = Form(None),
    conversation_id: str = Form(None),
    web_link: str = Form(None),
    attachments: list[UploadFile] = File(None),
):
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    attachment_paths = []
    if attachments:
        for f in attachments:
            if f.filename:
                ext = os.path.splitext(f.filename)[1]
                filename = f"{uuid.uuid4().hex}{ext}"
                path = os.path.join(UPLOAD_DIR, filename)
                with open(path, "wb") as out:
                    out.write(await f.read())
                attachment_paths.append(filename)

    db = get_db()
    try:
        if request_id is None and subject:
            match = CASE_RE.search(subject)
            if match:
                request = db.execute(
                    "SELECT id FROM requests WHERE UPPER(case_code) = UPPER(?) AND deleted_at IS NULL",
                    (match.group(1),),
                ).fetchone()
                if request:
                    request_id = request["id"]
        cur = db.execute(
            """INSERT OR IGNORE INTO emails
               (request_id, direction, sender, recipient, subject, body, sent_at, attachments,
                provider, external_id, internet_message_id, conversation_id, web_link)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (request_id, direction, sender, recipient, subject, body, sent_at,
             json.dumps(attachment_paths) if attachment_paths else None,
             provider, external_id, internet_message_id, conversation_id, web_link),
        )
        db.commit()
        if request_id:
            db.execute(
                "UPDATE requests SET last_response_at = ? WHERE id = ? AND ? = 'incoming'",
                (sent_at, request_id, direction),
            )
            db.commit()
        return {"id": cur.lastrowid, "request_id": request_id}
    finally:
        db.close()


@router.get("")
def list_emails(request_id: int = None):
    db = get_db()
    try:
        if request_id is not None:
            rows = db.execute(
                """SELECT e.*, r.case_code, r.title as request_title
                   FROM emails e LEFT JOIN requests r ON r.id = e.request_id
                   WHERE e.request_id = ? ORDER BY e.sent_at DESC, e.id DESC""",
                (request_id,),
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT e.*, r.case_code, r.title as request_title
                   FROM emails e LEFT JOIN requests r ON r.id = e.request_id
                   ORDER BY e.sent_at DESC, e.id DESC"""
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()
