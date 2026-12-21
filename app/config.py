import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# LinkedIn OAuth & API
CLIENT_ID = os.getenv("LINKEDIN_CLIENT_ID") or os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET") or os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI", "http://127.0.0.1:8000/auth/callback")
LINKEDIN_API_VERSION = os.getenv("LINKEDIN_API_VERSION", "202610")

# Supabase Postgres & Storage
SUPABASE_DB_URL = os.getenv("SUPABASE_DB_URL")
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "post-media")

# Internal cron protection (must match GitHub Actions secret)
CRON_SECRET = os.getenv("CRON_SECRET", "")

MAX_RETRIES = 3

# Public portfolio demo mode (disables real DB writes & LinkedIn OAuth)
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() in ("1", "true", "yes")

