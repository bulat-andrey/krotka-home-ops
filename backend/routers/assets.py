import re
import sqlite3
from contextlib import closing
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from auth import verify_auth
from database import get_db

router = APIRouter(prefix="/api/assets", dependencies=[Depends(verify_auth)])


class Asset(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    location: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    serial_number: str | None = None
    installation_year: int | None = Field(default=None, ge=1800, le=2200)
    service_contact: str | None = None
    last_service_at: date | None = None
    last_repair_at: date | None = None
    notes: str | None = None


@router.get("")
def list_assets():
    with closing(get_db()) as db:
        return [dict(row) for row in db.execute("SELECT * FROM assets ORDER BY code")]


def save_asset(asset: Asset, asset_id: int | None = None):
    values = asset.model_dump(mode="json")
    values["code"] = values["code"].upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]*", values["code"]):
        raise HTTPException(422, "Asset code must use letters, numbers, hyphens or underscores")
    columns = Asset.model_fields
    try:
        with closing(get_db()) as db, db:
            if asset_id is None:
                placeholders = ", ".join(f":{column}" for column in columns)
                asset_id = db.execute(
                    f"INSERT INTO assets ({', '.join(columns)}) VALUES ({placeholders})",
                    values,
                ).lastrowid
            else:
                assignments = ", ".join(f"{column} = :{column}" for column in columns)
                updated = db.execute(
                    f"UPDATE assets SET {assignments} WHERE id = :id", {**values, "id": asset_id}
                )
                if not updated.rowcount:
                    raise HTTPException(404, "Asset not found")
            return {"id": asset_id, **values}
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Asset code already exists") from exc


@router.post("", status_code=201)
def create_asset(asset: Asset):
    return save_asset(asset)


@router.put("/{asset_id}")
def update_asset(asset_id: int, asset: Asset):
    return save_asset(asset, asset_id)
