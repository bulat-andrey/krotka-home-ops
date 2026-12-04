from datetime import date

from fastapi import APIRouter, Depends

from auth import verify_auth
from database import get_db
from recommendations import ensure_recommendations_for_today

router = APIRouter(dependencies=[Depends(verify_auth)])


@router.get("/api/recommendations")
def get_recommendations():
    ensure_recommendations_for_today()
    conn = get_db()
    rows = conn.execute(
        """SELECT r.zone_id, z.name as zone_name, z.type as zone_type, z.sun_exposure as sun_exposure, r.status, r.reason
           FROM recommendations r
           JOIN zones z ON z.id = r.zone_id
           WHERE r.date = ?
           ORDER BY
               CASE r.status
                   WHEN 'Полить сегодня' THEN 0
                   WHEN 'Можно подождать' THEN 1
                   ELSE 2
               END,
               CASE z.type
                   WHEN 'bushes' THEN 0
                   WHEN 'hedge' THEN 1
                   WHEN 'tree' THEN 2
                   WHEN 'new_plants' THEN 3
                   WHEN 'lawn' THEN 4
                   ELSE 5
               END,
               COALESCE(z.code, z.name),
               z.name""",
        (date.today().isoformat(),),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
