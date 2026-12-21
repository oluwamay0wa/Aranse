import os
import secrets
import time
import urllib.parse
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile, Depends, status
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from supabase import Client, create_client

from app import config, db, linkedin_client

security = HTTPBasic()

ADMIN_USER = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASS = os.getenv("ADMIN_PASSWORD", "")

def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    if not ADMIN_PASS:
        return  # Allows local dev without a password if ADMIN_PASSWORD isn't set
    valid_user = secrets.compare_digest(credentials.username, ADMIN_USER)
    valid_pass = secrets.compare_digest(credentials.password, ADMIN_PASS)
    if not (valid_user and valid_pass):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Basic"},
        )

supabase_client: Optional[Client] = None
if config.SUPABASE_URL and config.SUPABASE_KEY:
    supabase_client = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)

SCOPES = "openid profile email w_member_social"
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not config.DEMO_MODE:
        db.init_db()
    yield


app = FastAPI(title="Ã€rÃ¡ná¹£áº¹Ì", lifespan=lifespan)


def _upload_to_supabase(file: UploadFile) -> str:
    if not supabase_client:
        raise HTTPException(
            status_code=500,
            detail="Supabase Storage is not configured (SUPABASE_URL / SUPABASE_KEY).",
        )
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    remote_name = f"media_{int(time.time())}_{secrets.token_hex(4)}{ext}"
    file_bytes = file.file.read()
    content_type = file.content_type or "application/octet-stream"

    supabase_client.storage.from_(config.STORAGE_BUCKET).upload(
        path=remote_name,
        file=file_bytes,
        file_options={"content-type": content_type},
    )
    return supabase_client.storage.from_(config.STORAGE_BUCKET).get_public_url(remote_name)


def _parse_iso_utc(raw_dt: str) -> datetime:
    try:
        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid scheduled_at timestamp.")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# --- Health & Auth Status ---

@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/auth/status")
def auth_status():
    if config.DEMO_MODE:
        return {"connected": True, "demo_mode": True, "author_urn": "urn:li:person:demo" }
    stored = db.get_tokens()
    if not stored or not stored.get("access_token"):
        return {"connected": False, "demo_mode": False}
    return {
        "connected": True,
        "demo_mode": False,
        "author_urn": stored.get("author_urn"),
        "expires_at": stored.get("expires_at"),
        "has_refresh_token": bool(stored.get("refresh_token")),
    }


@app.get("/auth/login")
def login_to_linkedin():
    if config.DEMO_MODE:
        raise HTTPException(status_code=403, detail="LinkedIn OAuth is disabled in Demo Mode.")
    if not config.CLIENT_ID or not config.CLIENT_SECRET:
        raise HTTPException(status_code=500, detail="CLIENT_ID / CLIENT_SECRET missing.")

    params = {
        "response_type": "code",
        "client_id": config.CLIENT_ID,
        "redirect_uri": config.REDIRECT_URI,
        "state": secrets.token_urlsafe(16),
        "scope": SCOPES,
    }
    return RedirectResponse(
        f"https://www.linkedin.com/oauth/v2/authorization?{urllib.parse.urlencode(params)}"
    )


@app.get("/auth/callback")
async def linkedin_callback(
    code: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
):
    if error:
        return {"error": error, "description": error_description}
    if not code:
        raise HTTPException(status_code=400, detail="Missing authorization code.")

    await linkedin_client.exchange_code_for_tokens(code)
    return RedirectResponse(url="/?connected=true")


# --- Posts CRUD API ---

@app.get("/api/posts")
def get_posts(status: Optional[str] = None):
    if config.DEMO_MODE:
        return []
    return db.list_posts(status=status)


@app.post("/api/posts", status_code=201)
def create_post(
    post_name: str = Form(...),
    content: str = Form(...),
    scheduled_at: str = Form(...),
    media: Optional[UploadFile] = File(None),
):
    if config.DEMO_MODE:
        raise HTTPException(status_code=403, detail="Disabled in Demo Mode.")
    if len(content.strip()) == 0:
        raise HTTPException(status_code=400, detail="Post content cannot be empty.")
    if len(content) > 3000:
        raise HTTPException(status_code=400, detail="Post content exceeds 3,000 characters.")

    run_dt = _parse_iso_utc(scheduled_at)
    if run_dt < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Cannot schedule posts in the past.")

    media_url = _upload_to_supabase(media) if media and media.filename else None
    return db.add_post(post_name.strip(), content.strip(), run_dt, media_url)


@app.put("/api/posts/{post_id}")
def edit_post(
    post_id: int,
    post_name: str = Form(...),
    content: str = Form(...),
    scheduled_at: str = Form(...),
    media: Optional[UploadFile] = File(None),
    keep_existing_media: bool = Form(True),
):
    if config.DEMO_MODE:
        raise HTTPException(status_code=403, detail="Disabled in Demo Mode.")
    existing = db.get_post_by_id(post_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Post not found.")
    if len(content) > 3000:
        raise HTTPException(status_code=400, detail="Post content exceeds 3,000 characters.")

    run_dt = _parse_iso_utc(scheduled_at)
    if media and media.filename:
        media_url = _upload_to_supabase(media)
    elif keep_existing_media:
        media_url = existing.get("media_url")
    else:
        media_url = None

    return db.update_post(post_id, post_name.strip(), content.strip(), run_dt, media_url)


@app.delete("/api/posts/{post_id}")
def remove_post(post_id: int):
    if config.DEMO_MODE:
        raise HTTPException(status_code=403, detail="Disabled in Demo Mode.")
    if not db.delete_post(post_id):
        raise HTTPException(status_code=404, detail="Post not found.")
    return {"deleted": True, "id": post_id}


# --- Internal Cron Endpoint ---

@app.post("/api/internal/publish-due")
def publish_due_posts(x_cron_secret: str = Header(default="")):
    if config.CRON_SECRET and not secrets.compare_digest(x_cron_secret, config.CRON_SECRET):
        raise HTTPException(status_code=401, detail="Invalid cron secret.")

    due = db.get_due_posts()
    results = {"checked": len(due), "published": [], "failed": []}

    for post in due:
        post_id = post["id"]
        try:
            post_urn = linkedin_client.publish_post(post["content"], post.get("media_url"))
            db.mark_published(post_id)
            results["published"].append({"id": post_id, "urn": post_urn})
        except Exception as e:
            db.record_failure(post_id, str(e), config.MAX_RETRIES)
            results["failed"].append({"id": post_id, "error": str(e)})

    return results


# --- Serve Frontend Dashboard ---
static_dir = os.path.join(config.BASE_DIR, "static")
if os.path.isdir(static_dir):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
