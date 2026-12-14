from contextlib import closing
from datetime import date as date_type
from datetime import datetime
import os
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Query

from auth import verify_auth
from database import get_db

router = APIRouter(prefix="/api", dependencies=[Depends(verify_auth)])

CASE_PREFIX = os.environ.get("CASE_CODE_PREFIX", "KRT")
GESTIA_EMAIL = os.environ.get("GESTIA_EMAIL", "")
REQUEST_FIELDS = (
    "title", "contractor_id", "work_item_id", "asset_id", "status", "sent_at",
    "due_at", "date_for_date", "estimated_completion_date", "last_response_at",
    "summary", "next_action",
)


def case_code_for(request_id: int, year: int | None = None) -> str:
    return f"{CASE_PREFIX}-{year or datetime.now().year}-{request_id:04d}"


def request_subject(case_code: str, title: str) -> str:
    return f"[#{case_code}] {title}"


CONTRACTOR_FIELDS = ("name", "email", "phone", "website", "specialty", "relationship_status", "notes")


@router.get("/contractors")
def list_contractors():
    db = get_db()
    try:
        result = []
        for row in db.execute("SELECT * FROM contractors ORDER BY name").fetchall():
            item = dict(row)
            address = (row["email"] or "").strip().lower()
            item["emails"] = [dict(mail) for mail in db.execute(
                """SELECT e.id,e.direction,e.sender,e.recipient,e.subject,e.sent_at,
                          r.case_code,r.title AS request_title
                   FROM emails e LEFT JOIN requests r ON r.id=e.request_id
                   WHERE lower(COALESCE(e.sender,'')) LIKE ? OR lower(COALESCE(e.recipient,'')) LIKE ?\n                      OR lower(COALESCE(e.body,'')) LIKE ?
                   ORDER BY e.sent_at DESC,e.id DESC""",
                (f"%{address}%",f"%{address}%",f"%{address}%")
            ).fetchall()] if address else []
            result.append(item)
        return result
    finally:
        db.close()


@router.post("/contractors", status_code=201)
def create_contractor(data: dict):
    name = data.get("name")
    if not isinstance(name,str) or not name.strip():
        raise HTTPException(422,"Contractor name is required")
    values = {k: (data.get(k).strip() or None if isinstance(data.get(k),str) else None) for k in CONTRACTOR_FIELDS}
    values["name"] = name.strip()
    with closing(get_db()) as db, db:
        try:
            cur=db.execute(f"INSERT INTO contractors ({','.join(CONTRACTOR_FIELDS)}) VALUES ({','.join('?' for _ in CONTRACTOR_FIELDS)})",
                           [values[k] for k in CONTRACTOR_FIELDS])
            return {"id":cur.lastrowid,**values,"emails":[]}
        except Exception as exc:
            if "UNIQUE" in str(exc): raise HTTPException(409,"Contractor already exists") from exc
            raise


@router.put("/contractors/{contractor_id}")
def update_contractor(contractor_id: int, data: dict):
    fields=[k for k in CONTRACTOR_FIELDS if k in data]
    if "name" in data and (not isinstance(data["name"],str) or not data["name"].strip()):
        raise HTTPException(422,"Contractor name is required")
    vals=[data[k].strip() or None if isinstance(data[k],str) else None for k in fields]
    if "name" in fields: vals[fields.index("name")]=data["name"].strip()
    with closing(get_db()) as db, db:
        if fields: db.execute(f"UPDATE contractors SET {','.join(k+'=?' for k in fields)} WHERE id=?",[ *vals,contractor_id])
        row=db.execute("SELECT * FROM contractors WHERE id=?",(contractor_id,)).fetchone()
        if row is None: raise HTTPException(404,"Contractor not found")
        return dict(row)


@router.post("/requests", status_code=201)
def create_request(data: dict):
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        raise HTTPException(422, "Request title is required")
    values = {"status": "draft", **data, "title": data["title"].strip()}
    values["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    fields = [key for key in REQUEST_FIELDS if key in values] + ["created_at"]
    with closing(get_db()) as db, db:
        validate_request_fields(db, values)
        placeholders = ", ".join("?" for _ in fields)
        cur = db.execute(
            f"INSERT INTO requests ({', '.join(fields)}) VALUES ({placeholders})",
            [values[key] for key in fields],
        )
        db.execute(
            "UPDATE requests SET case_code = ? WHERE id = ?",
            (case_code_for(cur.lastrowid), cur.lastrowid),
        )
        return dict(db.execute("SELECT * FROM requests WHERE id = ?", (cur.lastrowid,)).fetchone())


def validate_request_fields(db, values):
    asset_id = values.get("asset_id")
    if asset_id is not None and (
        type(asset_id) is not int
        or asset_id < 1
        or asset_id > 2**63 - 1
        or not db.execute("SELECT 1 FROM assets WHERE id = ?", (asset_id,)).fetchone()
    ):
        raise HTTPException(422, "Unknown asset")
    for key in ("date_for_date", "estimated_completion_date"):
        value = values.get(key)
        if value is not None:
            try:
                date_type.fromisoformat(value)
            except (TypeError, ValueError):
                raise HTTPException(422, f"{key} must be an ISO date") from None


@router.get("/requests/{request_id}/mail-draft")
def request_mail_draft(request_id: int):
    db = get_db()
    try:
        row = db.execute(
            "SELECT id, case_code, title, summary, next_action FROM requests WHERE id = ? AND deleted_at IS NULL",
            (request_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Request not found")
        code = row["case_code"] or case_code_for(row["id"])
        title = request_subject(code, row["title"])
        body_lines = [
            f"Zgłoszenie: {code}",
            "Adres: WM Krotka 12, Gdynia",
            "",
            row["summary"] or row["title"],
        ]
        if row["next_action"]:
            body_lines.extend(["", f"Prośba / następny krok: {row['next_action']}"])
        body_lines.extend(["", "Proszę o potwierdzenie przyjęcia zgłoszenia i informację o planowanym terminie."])
        body = "\n".join(body_lines)
        return {
            "case_code": code,
            "subject": title,
            "body": body,
            "recipient": GESTIA_EMAIL,
            "mailto": f"mailto:{urllib.parse.quote(GESTIA_EMAIL, safe='@')}?"
                      + urllib.parse.urlencode({"subject": title, "body": body}, quote_via=urllib.parse.quote),
        }
    finally:
        db.close()


@router.get("/requests")
def list_requests(status: str | None = None, contractor: int | None = Query(None), asset_id: int | None = None):
    db = get_db()
    today = date_type.today().isoformat()
    sql = """SELECT r.*, c.name as contractor_name, w.title as work_item_title,
                    a.code AS asset_code, a.name AS asset_name
             FROM requests r
             LEFT JOIN contractors c ON r.contractor_id = c.id
             LEFT JOIN work_items w ON r.work_item_id = w.id
             LEFT JOIN assets a ON r.asset_id = a.id
             WHERE r.deleted_at IS NULL"""
    params = []
    if status:
        sql += " AND r.status = ?"
        params.append(status)
    if contractor:
        sql += " AND r.contractor_id = ?"
        params.append(contractor)
    if asset_id is not None:
        sql += " AND r.asset_id = ?"
        params.append(asset_id)
    sql += """ ORDER BY
               CASE
                   WHEN r.due_at IS NOT NULL AND r.due_at < ? AND r.status NOT IN ('closed', 'answered') THEN 0
                   WHEN r.status = 'waiting' THEN 1
                   WHEN r.status = 'draft' THEN 2
                   ELSE 3
               END,
               CASE WHEN r.due_at IS NULL THEN 1 ELSE 0 END,
               r.due_at,
               r.id DESC"""
    params.append(today)
    rows = db.execute(sql, params).fetchall()
    db.close()
    return [dict(r) for r in rows]


@router.put("/requests/{request_id}")
def update_request(request_id: int, data: dict):
    fields = [key for key in REQUEST_FIELDS if key in data]
    with closing(get_db()) as db, db:
        validate_request_fields(db, data)
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            db.execute(
                f"UPDATE requests SET {assignments} WHERE id = ? AND deleted_at IS NULL",
                [*(data[key] for key in fields), request_id],
            )
        row = db.execute(
            "SELECT * FROM requests WHERE id = ? AND deleted_at IS NULL", (request_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Request not found")
        return dict(row)


@router.delete("/requests/{request_id}")
def delete_request(request_id: int):
    db = get_db()
    db.execute(
        "UPDATE requests SET deleted_at = ? WHERE id = ?",
        (datetime.utcnow().isoformat(timespec="seconds"), request_id),
    )
    db.commit()
    db.close()
    return {"ok": True}


@router.get("/requests/overdue")
def overdue_requests():
    db = get_db()
    today = date_type.today().isoformat()
    rows = db.execute(
        """SELECT r.*, c.name as contractor_name FROM requests r
           LEFT JOIN contractors c ON r.contractor_id = c.id
           WHERE r.deleted_at IS NULL AND r.due_at < ? AND r.status NOT IN ('closed', 'answered')
           ORDER BY r.due_at""",
        (today,),
    ).fetchall()
    db.close()
    return [dict(r) for r in rows]
