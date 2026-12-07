"""The scheduled run: wake up, find what is due, publish it, record what happened."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from .config import Config
from .instagram import InstagramClient, InstagramError
from .store import Item, QueueStore, utcnow


@dataclass
class TickResult:
    paused: bool = False
    considered: int = 0
    published: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    retrying: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    changed: bool = False

    @property
    def did_anything(self) -> bool:
        return bool(self.published or self.failed or self.retrying)

    def summary(self) -> str:
        if self.paused:
            return "Paused. Nothing published."
        if not self.considered:
            return "Nothing due. Standing by."
        parts = []
        if self.published:
            parts.append(f"published {len(self.published)}")
        if self.retrying:
            parts.append(f"{len(self.retrying)} will retry")
        if self.failed:
            parts.append(f"{len(self.failed)} failed")
        text = "Due: " + str(self.considered) + " -> " + ", ".join(parts or ["nothing done"])
        if self.notes:
            text += "\n" + "\n".join(self.notes)
        return text


def run_tick(
    cfg: Config,
    store: QueueStore | None = None,
    client: InstagramClient | None = None,
    now: datetime | None = None,
    log: Callable[[str], None] = print,
    force: bool = False,
) -> TickResult:
    """One publishing pass. Safe to call as often as you like.

    force=True ignores the pause switch, for an explicit `jarvis post` from a person.
    """
    now = now or utcnow()
    store = store or QueueStore()
    result = TickResult()

    if store.paused and not force:
        result.paused = True
        log("Paused: skipping this run.")
        return result

    due = store.due(now)
    result.considered = len(due)
    if not due:
        log("Nothing due.")
        return result

    cfg.require_credentials()
    client = client or InstagramClient(cfg)

    budget = cfg.daily_cap
    limit = client.publishing_limit()
    if limit.get("remaining") is not None:
        budget = min(budget, int(limit["remaining"]))
        log(f"Instagram says {limit['remaining']} API publishes left in the 24h window.")
    if budget <= 0:
        result.notes.append("Hit the daily publishing limit. Left everything queued for tomorrow.")
        return result

    for item in due:
        if budget <= 0:
            result.notes.append(f"Stopped at the daily cap; {item.id} and the rest stay queued.")
            break
        published = _publish_one(cfg, store, client, item, now, log)
        if published == "ok":
            result.published.append(item.id)
            budget -= 1
        elif published == "retry":
            result.retrying.append(item.id)
        else:
            result.failed.append(item.id)

    store.save()
    result.changed = store.path.exists()
    return result


def _publish_one(
    cfg: Config,
    store: QueueStore,
    client: InstagramClient,
    item: Item,
    now: datetime,
    log: Callable[[str], None],
) -> str:
    if cfg.dry_run:
        log(f"[dry run] would publish {item.id}: {item.image}")
        result = "ok"
        item.status = "published"
        item.media_id = "dry-run"
        item.last_error = "Dry run: not actually published."
        return result

    log(f"Publishing {item.id}: {item.image}")
    try:
        media_id = client.post_image(item.image, item.caption, item.alt_text or None)
    except InstagramError as exc:
        message = str(exc)
        store.record_failure(item, message, exc.permanent, cfg.max_attempts)
        log(f"  failed ({'permanent' if exc.permanent else 'will retry'}): {message}")
        return "failed" if item.status == "failed" else "retry"
    except Exception as exc:  # network hiccup, DNS, timeouts
        message = f"{type(exc).__name__}: {exc}"
        store.record_failure(item, message, False, cfg.max_attempts)
        log(f"  error, will retry: {message}")
        return "failed" if item.status == "failed" else "retry"

    store.mark_published(item, media_id, now)
    log(f"  published as media {media_id}")
    return "ok"
