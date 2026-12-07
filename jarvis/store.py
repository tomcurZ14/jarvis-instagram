"""The queue: a single JSON file that GitHub Actions commits back on every run."""

from __future__ import annotations

import json
import os
import secrets
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_QUEUE_PATH = Path("content") / "queue.json"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(raw: str) -> datetime:
    text = str(raw).strip().replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


@dataclass
class Item:
    id: str
    run_at: str
    image: str
    caption: str = ""
    alt_text: str = ""
    status: str = "queued"  # queued | published | failed | canceled
    attempts: int = 0
    created_at: str = ""
    published_at: str = ""
    media_id: str = ""
    last_error: str = ""
    source: str = "cli"

    @property
    def run_at_dt(self) -> datetime:
        return parse_iso(self.run_at)

    def due(self, now: datetime) -> bool:
        return self.status == "queued" and self.run_at_dt <= now


@dataclass
class State:
    version: int = 1
    paused: bool = False
    items: list[Item] = field(default_factory=list)


class QueueStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else DEFAULT_QUEUE_PATH
        self.state = self._load()

    # -- persistence -------------------------------------------------------
    def _load(self) -> State:
        if not self.path.exists():
            return State()
        raw = self.path.read_text(encoding="utf-8").strip()
        if not raw:
            return State()
        data = json.loads(raw)
        items = [Item(**{k: v for k, v in row.items() if k in Item.__dataclass_fields__}) for row in data.get("items", [])]
        return State(
            version=int(data.get("version", 1)),
            paused=bool(data.get("paused", False)),
            items=items,
        )

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": self.state.version,
            "paused": self.state.paused,
            "items": [asdict(item) for item in self.sorted_items()],
        }
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".queue-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # -- reads -------------------------------------------------------------
    @property
    def items(self) -> list[Item]:
        return self.state.items

    @property
    def paused(self) -> bool:
        return self.state.paused

    def sorted_items(self) -> list[Item]:
        return sorted(self.state.items, key=lambda item: (item.run_at, item.id))

    def get(self, item_id: str) -> Item | None:
        key = item_id.strip().lower()
        for item in self.state.items:
            if item.id.lower() == key:
                return item
        # Also accept a unique prefix so `jarvis cancel p2026` is forgiving.
        matches = [item for item in self.state.items if item.id.lower().startswith(key)]
        return matches[0] if len(matches) == 1 else None

    def due(self, now: datetime) -> list[Item]:
        return sorted([i for i in self.state.items if i.due(now)], key=lambda i: i.run_at_dt)

    def queued(self) -> list[Item]:
        return [i for i in self.sorted_items() if i.status == "queued"]

    def upcoming(self, limit: int = 10) -> list[Item]:
        return self.queued()[:limit]

    def counts(self) -> dict[str, int]:
        out = {"queued": 0, "published": 0, "failed": 0, "canceled": 0}
        for item in self.state.items:
            out[item.status] = out.get(item.status, 0) + 1
        return out

    # -- writes ------------------------------------------------------------
    def add(
        self,
        image: str,
        caption: str = "",
        run_at: datetime | None = None,
        alt_text: str = "",
        source: str = "cli",
        now: datetime | None = None,
    ) -> Item:
        moment = run_at or now or utcnow()
        stamp = moment.astimezone(timezone.utc)
        item = Item(
            id=f"p{stamp:%Y%m%d%H%M%S}-{secrets.token_hex(2)}",
            run_at=to_iso(stamp),
            image=image,
            caption=caption,
            alt_text=alt_text,
            created_at=to_iso(now or utcnow()),
            source=source,
        )
        self.state.items.append(item)
        return item

    def cancel(self, item_id: str) -> Item | None:
        item = self.get(item_id)
        if item and item.status == "queued":
            item.status = "canceled"
            item.last_error = "Canceled by request."
        return item

    def pause(self) -> None:
        self.state.paused = True

    def resume(self) -> None:
        self.state.paused = False

    def mark_published(self, item: Item, media_id: str, now: datetime | None = None) -> None:
        item.status = "published"
        item.media_id = media_id
        item.published_at = to_iso(now or utcnow())
        item.last_error = ""

    def record_failure(self, item: Item, message: str, permanent: bool, max_attempts: int) -> None:
        item.attempts += 1
        item.last_error = message
        if permanent or item.attempts >= max_attempts:
            item.status = "failed"
