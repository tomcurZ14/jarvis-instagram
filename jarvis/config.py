"""Configuration, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_API_HOST = "graph.instagram.com"
DEFAULT_API_VERSION = "v27.0"


class ConfigError(RuntimeError):
    """A required setting is missing or unusable."""


@dataclass(frozen=True)
class Config:
    ig_user_id: str = ""
    access_token: str = ""
    api_host: str = DEFAULT_API_HOST
    api_version: str = DEFAULT_API_VERSION
    tz: str = "UTC"
    media_base_url: str = ""
    daily_cap: int = 50
    max_attempts: int = 3
    dry_run: bool = False

    # Optional: an OpenAI-compatible endpoint used to write captions.
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    @property
    def tzinfo(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.tz)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ConfigError(
                f"JARVIS_TZ='{self.tz}' is not a timezone I know. "
                "Use a name like 'Europe/London' or 'America/New_York'."
            ) from exc

    @property
    def has_credentials(self) -> bool:
        return bool(self.ig_user_id and self.access_token)

    def require_credentials(self) -> None:
        if self.has_credentials:
            return
        missing = [
            name
            for name, value in (("IG_USER_ID", self.ig_user_id), ("IG_ACCESS_TOKEN", self.access_token))
            if not value
        ]
        raise ConfigError(
            "I need " + " and ".join(missing) + " before I can talk to Instagram. "
            "Add them as repository secrets (see SETUP.md)."
        )

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env

        def get(name: str, default: str = "") -> str:
            return (env.get(name) or default).strip()

        return cls(
            ig_user_id=get("IG_USER_ID"),
            access_token=get("IG_ACCESS_TOKEN"),
            api_host=get("IG_API_HOST", DEFAULT_API_HOST) or DEFAULT_API_HOST,
            api_version=get("IG_API_VERSION", DEFAULT_API_VERSION) or DEFAULT_API_VERSION,
            tz=get("JARVIS_TZ", "UTC") or "UTC",
            media_base_url=get("IG_MEDIA_BASE_URL"),
            daily_cap=_int(get("JARVIS_DAILY_CAP"), 50),
            max_attempts=_int(get("JARVIS_MAX_ATTEMPTS"), 3),
            dry_run=get("JARVIS_DRY_RUN").lower() in {"1", "true", "yes", "on"},
            llm_base_url=get("LLM_BASE_URL").rstrip("/"),
            llm_api_key=get("LLM_API_KEY"),
            llm_model=get("LLM_MODEL"),
        )


def _int(raw: str, default: int) -> int:
    try:
        return max(1, int(raw))
    except (TypeError, ValueError):
        return default
