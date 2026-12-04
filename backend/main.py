import asyncio
import os
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from auth import SESSION_TTL_SECONDS, authenticate_user, create_session_token, ensure_default_admin_user
from database import init_db
from database import get_db
from recommendations import generate_recommendations
from weather import fetch_weather
from outlook import sync_mail

UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "/data/uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    ensure_default_admin_user()

    async def fetch_and_recommend():
        await fetch_weather()
        generate_recommendations()

    scheduler = AsyncIOScheduler(timezone=ZoneInfo("Europe/Warsaw"))
    scheduler.add_job(fetch_and_recommend, "cron", hour="6,18", minute=0)
    if os.environ.get("OUTLOOK_CLIENT_ID") and os.environ.get("OUTLOOK_CLIENT_SECRET") and os.environ.get("OUTLOOK_REDIRECT_URI"):
        async def sync_connected_outlook():
            db = get_db()
            try:
                user_ids = [row["user_id"] for row in db.execute("SELECT user_id FROM outlook_connections").fetchall()]
            finally:
                db.close()
            for user_id in user_ids:
                try:
                    await sync_mail(user_id)
                except Exception as exc:
                    print(f"Outlook sync failed for user {user_id}: {exc}", flush=True)

        scheduler.add_job(
            sync_connected_outlook,
            "interval",
            minutes=int(os.environ.get("OUTLOOK_SYNC_INTERVAL_MINUTES", "5")),
            max_instances=1,
            coalesce=True,
        )
    scheduler.start()
    # Run initial fetch on startup
    asyncio.create_task(fetch_and_recommend())
    yield
    scheduler.shutdown()


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def disable_browser_cache(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/login")
async def login(request: Request):
    body = await request.json()
    username = body.get("username", "admin")
    password = body.get("password", "")
    user = authenticate_user(username, password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid password")
    response = JSONResponse({"ok": True, "user": user})
    response.set_cookie(
        "session",
        create_session_token(user["username"]),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    return response


@app.post("/api/logout")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie("session", path="/")
    return response


# Register routers
from routers.mowing import router as mowing_router  # noqa: E402
from routers.requests import router as requests_router  # noqa: E402
from routers.emails import router as emails_router  # noqa: E402
from routers.watering import router as watering_router  # noqa: E402
from routers.events import router as events_router  # noqa: E402
from routers.recommendations import router as recommendations_router  # noqa: E402
from routers.dashboard import router as dashboard_router  # noqa: E402
from routers.users import router as users_router  # noqa: E402
from routers.finance import router as finance_router  # noqa: E402
from routers.workitems import router as workitems_router  # noqa: E402
from outlook import router as outlook_router  # noqa: E402
from routers.assets import router as assets_router  # noqa: E402

app.include_router(mowing_router)
app.include_router(requests_router)
app.include_router(emails_router)
app.include_router(watering_router)
app.include_router(events_router)
app.include_router(recommendations_router)
app.include_router(dashboard_router)
app.include_router(users_router)
app.include_router(finance_router)
app.include_router(workitems_router)
app.include_router(outlook_router)
app.include_router(assets_router)

# Mount frontend static files (after API routes so /api/* takes priority)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
app.mount("/", StaticFiles(directory="/app/static", html=True), name="static")
