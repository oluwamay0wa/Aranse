import time
from typing import Optional

import httpx

from app import config, db

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
POSTS_URL = "https://api.linkedin.com/rest/posts"
IMAGES_INIT_URL = "https://api.linkedin.com/rest/images?action=initializeUpload"
DOCUMENTS_INIT_URL = "https://api.linkedin.com/rest/documents?action=initializeUpload"


def normalize_person_urn(raw_sub: str) -> str:
    sub = raw_sub.strip()
    return sub if sub.startswith("urn:li:person:") else f"urn:li:person:{sub}"


def _rest_headers(access_token: str) -> dict:
    return {
        "Authorization": f"Bearer {access_token}",
        "Linkedin-Version": config.LINKEDIN_API_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }


async def exchange_code_for_tokens(code: str) -> dict:
    """Exchanges an OAuth authorization code for tokens and fetches the member URN."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": config.REDIRECT_URI,
        "client_id": config.CLIENT_ID,
        "client_secret": config.CLIENT_SECRET,
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        token_resp = await client.post(
            TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        if token_resp.status_code != 200:
            print("LinkedIn OAuth error:", token_resp.status_code, token_resp.text)

        token_resp.raise_for_status()
        token_data = token_resp.json()

        access_token = token_data["access_token"]
        expires_at = (
            int(time.time()) + int(token_data["expires_in"])
            if "expires_in" in token_data
            else None
        )

        # Immediately fetch OIDC profile URN
        userinfo_resp = await client.get(
            USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        userinfo_resp.raise_for_status()
        raw_sub = userinfo_resp.json().get("sub")
        author_urn = normalize_person_urn(raw_sub) if raw_sub else None

    if token_resp.status_code != 200:
        raise RuntimeError(
            f"LinkedIn token exchange failed ({token_resp.status_code}): {token_resp.text}"
        )

    return db.save_tokens(
        access_token=access_token,
        refresh_token=token_data.get("refresh_token"),
        author_urn=author_urn,
        expires_at=expires_at,
    )


def refresh_access_token() -> str:
    """Exchanges stored refresh_token for a new access_token in Supabase."""
    stored = db.get_tokens() or {}
    refresh_token = stored.get("refresh_token")

    if not config.CLIENT_ID or not config.CLIENT_SECRET:
        raise RuntimeError("CLIENT_ID and CLIENT_SECRET are missing.")
    if not refresh_token:
        raise RuntimeError("No refresh_token stored. Re-authenticate via /auth/login.")

    payload = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": config.CLIENT_ID,
        "client_secret": config.CLIENT_SECRET,
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            TOKEN_URL,
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Token refresh failed ({resp.status_code}): {resp.text}")
        data = resp.json()

    expires_at = int(time.time()) + int(data["expires_in"]) if "expires_in" in data else None
    saved = db.save_tokens(
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token"),
        expires_at=expires_at,
    )
    return saved["access_token"]


def _request_with_auth(
    client: httpx.Client,
    method: str,
    url: str,
    headers: dict,
    **kwargs,
) -> httpx.Response:
    resp = client.request(method, url, headers=headers, **kwargs)
    if resp.status_code == 401:
        new_token = refresh_access_token()
        headers["Authorization"] = f"Bearer {new_token}"
        resp = client.request(method, url, headers=headers, **kwargs)
    return resp


def _upload_media(
    client: httpx.Client,
    headers: dict,
    author_urn: str,
    media_url: str,
) -> tuple[str, str]:
    """Downloads media from Supabase Storage URL and uploads to LinkedIn."""
    dl_resp = client.get(media_url, follow_redirects=True)
    dl_resp.raise_for_status()
    file_bytes = dl_resp.content

    is_pdf = media_url.split("?")[0].lower().endswith(".pdf")
    init_url = DOCUMENTS_INIT_URL if is_pdf else IMAGES_INIT_URL
    urn_key = "document" if is_pdf else "image"

    init_resp = _request_with_auth(
        client,
        "POST",
        init_url,
        headers=headers,
        json={"initializeUploadRequest": {"owner": author_urn}},
    )
    init_resp.raise_for_status()
    value = init_resp.json()["value"]
    upload_url = value["uploadUrl"]
    asset_urn = value[urn_key]

    upload_resp = client.put(
        upload_url,
        headers={"Authorization": headers["Authorization"]},
        content=file_bytes,
    )
    upload_resp.raise_for_status()
    return asset_urn, ("PDF Document" if is_pdf else "Image")


def publish_post(content: str, media_url: Optional[str] = None) -> str:
    """Publishes a text, image, or PDF document post via LinkedIn's /rest/posts API."""
    stored = db.get_tokens()
    if not stored or not stored.get("access_token") or not stored.get("author_urn"):
        raise RuntimeError("LinkedIn account is not connected. Visit /auth/login first.")

    access_token = stored["access_token"]
    author_urn = stored["author_urn"]
    headers = _rest_headers(access_token)

    payload = {
        "author": author_urn,
        "commentary": content,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }

    with httpx.Client(timeout=60.0) as client:
        if media_url:
            asset_urn, title = _upload_media(client, headers, author_urn, media_url)
            payload["content"] = {"media": {"id": asset_urn, "title": title}}

        resp = _request_with_auth(client, "POST", POSTS_URL, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.headers.get("x-restli-id", "published")