"""Thin client for the official Instagram publishing API.

Two-step publish, exactly as Meta documents it:
  1. POST /<IG_ID>/media        -> container id (Instagram downloads your media)
  2. POST /<IG_ID>/media_publish -> live post

Works with either API host:
  graph.instagram.com  (Instagram API with Instagram Login -- no Facebook Page)
  graph.facebook.com   (Instagram API with Facebook Login -- needs a linked Page)
"""

from __future__ import annotations

import time
from typing import Any, Callable

import requests

from .config import Config

READY_STATES = {"FINISHED", "PUBLISHED"}
DEAD_STATES = {"ERROR", "EXPIRED"}

# Meta error code -> what it actually means and what to do about it.
_HINTS: dict[int, str] = {
    1: "Instagram returned an unknown error. I'll retry on the next run.",
    2: "Instagram is having a temporary problem. I'll retry on the next run.",
    4: "The app hit its rate limit. I'll slow down and retry on the next run.",
    17: "The account hit its rate limit. I'll retry later.",
    100: "Instagram rejected a parameter. Check that the image URL is public and ends in .jpg or .jpeg.",
    190: "The access token is invalid or expired. Get a fresh one and update the IG_ACCESS_TOKEN secret.",
    324: "Instagram needs a valid image_url. It must be publicly reachable without a login.",
    613: "Too many requests in a short time. I'll back off and retry on the next run.",
    9004: "Instagram could not download that image. It must be a public JPEG URL.",
    9007: "Instagram could not process the media. Try a different JPEG.",
    2207003: "The image aspect ratio is outside Instagram's allowed range (4:5 to 1.91:1).",
    2207020: "The media container expired before it was published. I'll start again next run.",
    36003: "The image aspect ratio is outside Instagram's allowed range (4:5 to 1.91:1).",
    36803: "Instagram only accepts JPEG images. Convert the file to .jpg and try again.",
}

# Codes that will never succeed on retry; fail the post immediately instead of
# burning attempts and confusing the log.
_PERMANENT = {100, 190, 324, 9004, 9007, 2207003, 36003, 36803}


class InstagramError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        subcode: int | None = None,
        http_status: int | None = None,
        permanent: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.subcode = subcode
        self.http_status = http_status
        if permanent is not None:
            self.permanent = permanent
        else:
            self.permanent = code in _PERMANENT or (http_status is not None and 400 <= http_status < 500 and code is None)

    permanent: bool = False


def friendly_message(err: dict[str, Any], http_status: int | None = None) -> str:
    code = err.get("code")
    detail = err.get("error_user_msg") or err.get("message") or "Instagram rejected the request."
    hint = _HINTS.get(code) if isinstance(code, int) else None
    if hint:
        return f"{hint} (Instagram said: {detail})"
    if http_status:
        return f"{detail} (HTTP {http_status})"
    return str(detail)


class InstagramClient:
    def __init__(
        self,
        cfg: Config,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        poll_seconds: float = 3.0,
    ) -> None:
        self.cfg = cfg
        self.session = session or requests.Session()
        self._sleep = sleep
        self._poll = poll_seconds

    @property
    def base(self) -> str:
        return f"https://{self.cfg.api_host}/{self.cfg.api_version}"

    # -- transport ---------------------------------------------------------
    def _call(self, method: str, path: str, **params: Any) -> dict[str, Any]:
        payload = {k: v for k, v in params.items() if v is not None}
        payload["access_token"] = self.cfg.access_token
        url = f"{self.base}/{path}"
        kwargs: dict[str, Any] = {"timeout": 60}
        if method == "GET":
            kwargs["params"] = payload
        else:
            kwargs["data"] = payload

        resp = self.session.request(method, url, **kwargs)
        try:
            body = resp.json()
        except ValueError:
            body = {}

        if resp.status_code >= 400 or (isinstance(body, dict) and "error" in body):
            err = body.get("error") if isinstance(body, dict) else {}
            err = err if isinstance(err, dict) else {}
            raise InstagramError(
                friendly_message(err, resp.status_code),
                code=err.get("code"),
                subcode=err.get("error_subcode"),
                http_status=resp.status_code,
            )
        if not isinstance(body, dict):
            raise InstagramError("Instagram sent back something unexpected.")
        return body

    # -- account -----------------------------------------------------------
    def account(self) -> dict[str, Any]:
        """Best-effort account details. Never raises: display only."""
        try:
            return self._call(
                "GET",
                self.cfg.ig_user_id,
                fields="username,account_type,media_count",
            )
        except InstagramError:
            return {}

    def publishing_limit(self) -> dict[str, Any]:
        """How many API publishes are left in the rolling 24h window."""
        try:
            body = self._call(
                "GET",
                f"{self.cfg.ig_user_id}/content_publishing_limit",
                fields="quota_usage,config",
            )
        except InstagramError:
            return {}
        rows = body.get("data") or []
        row = rows[0] if rows and isinstance(rows[0], dict) else {}
        config = row.get("config") or {}
        total = config.get("quota_total")
        used = row.get("quota_usage")
        if not isinstance(total, int):
            total = None
        if not isinstance(used, int):
            used = None
        remaining = None
        if total is not None and used is not None:
            remaining = max(0, total - used)
        return {"total": total, "used": used, "remaining": remaining}

    # -- publishing --------------------------------------------------------
    def create_container(
        self,
        image_url: str,
        caption: str = "",
        alt_text: str | None = None,
    ) -> str:
        body = self._call(
            "POST",
            f"{self.cfg.ig_user_id}/media",
            image_url=image_url,
            caption=caption or None,
            alt_text=alt_text or None,
        )
        container_id = body.get("id")
        if not container_id:
            raise InstagramError("Instagram did not return a media container id.")
        return str(container_id)

    def container_status(self, container_id: str) -> str:
        body = self._call("GET", container_id, fields="status_code,status")
        status = body.get("status_code")
        return str(status) if status else "UNKNOWN"

    def wait_until_ready(self, container_id: str, timeout: float = 300.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            status = self.container_status(container_id)
            if status in READY_STATES:
                return status
            if status in DEAD_STATES:
                raise InstagramError(
                    f"Instagram could not process the image (container status {status}). "
                    "It is usually the file: send a standard JPEG between 320 and 1440 pixels wide.",
                    permanent=True,
                )
            if time.monotonic() >= deadline:
                raise InstagramError(
                    "Instagram took too long to process the image. I'll retry on the next run."
                )
            self._sleep(self._poll)

    def publish(self, container_id: str) -> str:
        body = self._call(
            "POST",
            f"{self.cfg.ig_user_id}/media_publish",
            creation_id=container_id,
        )
        media_id = body.get("id")
        if not media_id:
            raise InstagramError("Instagram published but did not return a media id.")
        return str(media_id)

    def post_image(self, image_url: str, caption: str = "", alt_text: str | None = None) -> str:
        container_id = self.create_container(image_url, caption, alt_text)
        self.wait_until_ready(container_id)
        return self.publish(container_id)

    def refresh_token(self) -> dict[str, Any]:
        """Swap a long-lived Instagram token for a fresh 60-day one."""
        url = f"https://{self.cfg.api_host}/refresh_access_token"
        resp = self.session.request(
            "GET",
            url,
            params={"grant_type": "ig_refresh_token", "access_token": self.cfg.access_token},
            timeout=60,
        )
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400 or not isinstance(body, dict) or "access_token" not in body:
            err = body.get("error", {}) if isinstance(body, dict) else {}
            raise InstagramError(friendly_message(err if isinstance(err, dict) else {}, resp.status_code))
        return body
