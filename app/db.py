from datetime import datetime
from typing import Optional

import psycopg2
from psycopg2.extras import RealDictCursor

from app.config import SUPABASE_DB_URL


def _get_connection():
    if not SUPABASE_DB_URL:
        raise RuntimeError("SUPABASE_DB_URL is not set in environment variables.")
    return psycopg2.connect(SUPABASE_DB_URL)


def init_db() -> None:
    """Ensures required tables exist without disturbing existing rows."""
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS public.linkedin_tokens (
                    id INTEGER PRIMARY KEY DEFAULT 1,
                    access_token TEXT NOT NULL,
                    refresh_token TEXT,
                    author_urn TEXT,
                    expires_at BIGINT,
                    updated_at TIMESTAMPTZ DEFAULT NOW()
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS public.posts (
                    id SERIAL PRIMARY KEY,
                    post_name TEXT NOT NULL DEFAULT 'Untitled Post',
                    content TEXT NOT NULL,
                    media_url TEXT,
                    scheduled_at TIMESTAMPTZ NOT NULL,
                    status VARCHAR DEFAULT 'PENDING',
                    retry_count INTEGER DEFAULT 0,
                    error_message TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """)
        conn.commit()


# --- OAuth Token Storage ---

def save_tokens(
    access_token: str,
    refresh_token: Optional[str] = None,
    author_urn: Optional[str] = None,
    expires_at: Optional[int] = None,
) -> dict:
    existing = get_tokens() or {}
    final_refresh = refresh_token if refresh_token is not None else existing.get("refresh_token")
    final_urn = author_urn if author_urn is not None else existing.get("author_urn")
    final_expires = expires_at if expires_at is not None else existing.get("expires_at")

    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO public.linkedin_tokens
                    (id, access_token, refresh_token, author_urn, expires_at, updated_at)
                VALUES (1, %s, %s, %s, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    access_token = EXCLUDED.access_token,
                    refresh_token = COALESCE(EXCLUDED.refresh_token, linkedin_tokens.refresh_token),
                    author_urn = COALESCE(EXCLUDED.author_urn, linkedin_tokens.author_urn),
                    expires_at = COALESCE(EXCLUDED.expires_at, linkedin_tokens.expires_at),
                    updated_at = NOW()
                RETURNING id, access_token, refresh_token, author_urn, expires_at, updated_at
                """,
                (access_token, final_refresh, final_urn, final_expires),
            )
            row = cur.fetchone()
        conn.commit()
    return dict(row)


def get_tokens() -> Optional[dict]:
    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT access_token, refresh_token, author_urn, expires_at, updated_at "
                "FROM public.linkedin_tokens WHERE id = 1"
            )
            row = cur.fetchone()
    return dict(row) if row else None


# --- Posts CRUD ---

def add_post(
    post_name: str,
    content: str,
    scheduled_at: datetime,
    media_url: Optional[str] = None,
) -> dict:
    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO public.posts (post_name, content, media_url, scheduled_at, status)
                VALUES (%s, %s, %s, %s, 'PENDING')
                RETURNING id, post_name, content, media_url, scheduled_at, status,
                          retry_count, error_message, created_at
                """,
                (post_name, content, media_url, scheduled_at),
            )
            row = cur.fetchone()
        conn.commit()
    return dict(row)


def list_posts(status: Optional[str] = None) -> list[dict]:
    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if status:
                cur.execute(
                    """
                    SELECT id, post_name, content, media_url, scheduled_at, status,
                           retry_count, error_message, created_at
                    FROM public.posts
                    WHERE status = %s
                    ORDER BY scheduled_at ASC
                    """,
                    (status,),
                )
            else:
                cur.execute(
                    """
                    SELECT id, post_name, content, media_url, scheduled_at, status,
                           retry_count, error_message, created_at
                    FROM public.posts
                    ORDER BY scheduled_at ASC
                    """
                )
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def get_post_by_id(post_id: int) -> Optional[dict]:
    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, post_name, content, media_url, scheduled_at, status,
                       retry_count, error_message, created_at
                FROM public.posts
                WHERE id = %s
                """,
                (post_id,),
            )
            row = cur.fetchone()
    return dict(row) if row else None


def get_due_posts() -> list[dict]:
    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, post_name, content, media_url, scheduled_at, retry_count
                FROM public.posts
                WHERE status = 'PENDING' AND scheduled_at <= NOW()
                ORDER BY scheduled_at ASC
                """
            )
            rows = cur.fetchall()
    return [dict(r) for r in rows]


def update_post(
    post_id: int,
    post_name: str,
    content: str,
    scheduled_at: datetime,
    media_url: Optional[str] = None,
) -> Optional[dict]:
    with _get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                UPDATE public.posts
                SET post_name = %s,
                    content = %s,
                    scheduled_at = %s,
                    media_url = %s,
                    status = 'PENDING',
                    retry_count = 0,
                    error_message = NULL
                WHERE id = %s
                RETURNING id, post_name, content, media_url, scheduled_at, status,
                          retry_count, error_message, created_at
                """,
                (post_name, content, scheduled_at, media_url, post_id),
            )
            row = cur.fetchone()
        conn.commit()
    return dict(row) if row else None


def delete_post(post_id: int) -> bool:
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM public.posts WHERE id = %s", (post_id,))
            deleted = cur.rowcount > 0
        conn.commit()
    return deleted


def mark_published(post_id: int) -> None:
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.posts
                SET status = 'PUBLISHED', error_message = NULL
                WHERE id = %s
                """,
                (post_id,),
            )
        conn.commit()


def record_failure(post_id: int, error_message: str, max_retries: int) -> None:
    with _get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.posts
                SET retry_count = retry_count + 1,
                    error_message = %s,
                    status = CASE
                        WHEN retry_count + 1 >= %s THEN 'FAILED'
                        ELSE 'PENDING'
                    END
                WHERE id = %s
                """,
                (error_message[:1000], max_retries, post_id),
            )
        conn.commit()