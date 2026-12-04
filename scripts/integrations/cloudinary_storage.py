"""Cloudinary media hosting for Step 10 (Final Export), through the official Python SDK.

Credentials come from CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET (the skill's .env or
the process environment). They are passed only to the SDK and never logged or written to a report.

Uploads never overwrite: an existing public ID whose bytes match the local file (Cloudinary's etag is the MD5)
is reused, and one whose bytes differ is a conflict. Files are uploaded as-is, with no transformation.
Delivery is verified by downloading the secure URL and comparing the SHA-256 with the approved file.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

ENV_NAMES = ("CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET")
LARGE_FILE_BYTES = 20 * 1024 * 1024          # upload_large (chunked) above this size
CHUNK_BYTES = 6 * 1024 * 1024


class CloudinaryUnavailable(RuntimeError):
    """Missing or rejected credentials, or the service could not be reached."""


class CloudinaryConflict(RuntimeError):
    """The public ID already holds different bytes; nothing is overwritten."""


def md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def missing_env(env) -> list[str]:
    return [n for n in ENV_NAMES if not (env.get(n) or "").strip()]


class CloudinaryClient:
    """The few operations Step 10 needs. Tests substitute a fake with the same methods."""

    def __init__(self, cloud_name: str, api_key: str, api_secret: str, *, max_attempts: int = 3,
                 sleep=time.sleep):
        import cloudinary
        self._cfg = cloudinary.Config()
        self._cfg.update(cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True)
        self.cloud_name = cloud_name
        self.max_attempts = max_attempts
        self.sleep = sleep

    @classmethod
    def from_env(cls, env, **kw) -> "CloudinaryClient":
        missing = missing_env(env)
        if missing:
            raise CloudinaryUnavailable(f"Cloudinary is not configured: set {', '.join(missing)}")
        try:
            import cloudinary  # noqa: F401  (availability check only)
        except ImportError:
            raise CloudinaryUnavailable("the cloudinary package is not installed: pip install -r requirements.txt")
        return cls(*(env[n].strip() for n in ENV_NAMES), **kw)

    def _opts(self) -> dict:
        return {"cloud_name": self._cfg.cloud_name, "api_key": self._cfg.api_key,
                "api_secret": self._cfg.api_secret, "secure": True}

    def _call(self, fn, *args, **kw):
        import cloudinary.exceptions as ex
        for attempt in range(1, self.max_attempts + 1):
            try:
                return fn(*args, **kw, **self._opts())
            except ex.AuthorizationRequired:
                raise CloudinaryUnavailable("Cloudinary rejected the credentials (check the API key and secret)")
            except ex.NotFound:
                raise
            except (ex.RateLimited, ex.GeneralError) as e:
                if attempt == self.max_attempts:
                    raise CloudinaryUnavailable(f"Cloudinary request failed after {attempt} attempts ({type(e).__name__})")
                self.sleep(min(2 ** attempt, 20))
            except ex.Error as e:
                # BadRequest, NotAllowed and similar are not transient; the message names the problem, not secrets
                raise CloudinaryUnavailable(f"Cloudinary refused the request ({type(e).__name__}: {str(e)[:200]})")
            except OSError as e:
                if attempt == self.max_attempts:
                    raise CloudinaryUnavailable(f"Cloudinary could not be reached ({type(e).__name__})")
                self.sleep(min(2 ** attempt, 20))

    # -- operations
    def check(self) -> dict:
        import cloudinary.api
        self._call(cloudinary.api.ping)
        usage = self._call(cloudinary.api.usage) or {}
        return {"cloud_name": self.cloud_name, "plan": usage.get("plan"),
                "credits_used_percent": (usage.get("credits") or {}).get("used_percent")}

    def find(self, public_id: str, resource_type: str) -> dict | None:
        import cloudinary.api
        import cloudinary.exceptions as ex
        try:
            return dict(self._call(cloudinary.api.resource, public_id, resource_type=resource_type, type="upload"))
        except ex.NotFound:
            return None

    def upload(self, path: Path, public_id: str, resource_type: str) -> dict:
        import cloudinary.uploader
        opts = {"public_id": public_id, "resource_type": resource_type, "type": "upload", "overwrite": False,
                "unique_filename": False, "use_filename": False, "invalidate": False}
        if Path(path).stat().st_size > LARGE_FILE_BYTES:
            return dict(self._call(cloudinary.uploader.upload_large, str(path), chunk_size=CHUNK_BYTES, **opts))
        return dict(self._call(cloudinary.uploader.upload, str(path), **opts))


def fetch_sha256(url: str, *, timeout: float = 60.0, attempts: int = 3, sleep=time.sleep) -> dict:
    """Download a delivery URL the way n8n would (anonymous GET) and hash the body."""
    import httpx
    last = None
    for attempt in range(1, attempts + 1):
        try:
            h, size = hashlib.sha256(), 0
            with httpx.stream("GET", url, timeout=timeout, follow_redirects=True) as r:
                if r.status_code != 200:
                    last = {"ok": False, "http_status": r.status_code, "error": f"HTTP {r.status_code}"}
                    if r.status_code < 500 and r.status_code != 429:
                        return last
                else:
                    for chunk in r.iter_bytes():
                        h.update(chunk)
                        size += len(chunk)
                    return {"ok": True, "http_status": 200, "sha256": h.hexdigest(), "bytes": size,
                            "content_type": r.headers.get("content-type")}
        except httpx.HTTPError as e:
            last = {"ok": False, "http_status": None, "error": type(e).__name__}
        if attempt < attempts:
            sleep(2 ** attempt)
    return last
