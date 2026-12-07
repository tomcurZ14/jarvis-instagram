from datetime import datetime, timedelta, timezone

from jarvis.config import Config
from jarvis.engine import run_tick
from jarvis.instagram import InstagramError
from jarvis.store import QueueStore

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


class StubClient:
    def __init__(self, error=None, remaining=100):
        self.error = error
        self.remaining = remaining
        self.posted = []

    def publishing_limit(self):
        return {"total": 100, "used": 100 - self.remaining, "remaining": self.remaining}

    def post_image(self, url, caption="", alt_text=None):
        if self.error:
            raise self.error
        self.posted.append((url, caption))
        return f"media-{len(self.posted)}"


def cfg(**overrides):
    base = dict(ig_user_id="1", access_token="t")
    base.update(overrides)
    return Config(**base)


def quiet(_msg):
    pass


def test_publishes_only_due_items(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    due = store.add("https://x/1.jpg", "one", run_at=NOW - timedelta(minutes=1))
    store.add("https://x/2.jpg", "two", run_at=NOW + timedelta(hours=1))
    store.save()

    client = StubClient()
    result = run_tick(cfg(), store=store, client=client, now=NOW, log=quiet)

    assert result.published == [due.id]
    assert client.posted == [("https://x/1.jpg", "one")]
    assert store.get(due.id).status == "published"
    assert store.get(due.id).media_id == "media-1"


def test_pause_blocks_everything(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    store.add("https://x/1.jpg", run_at=NOW - timedelta(minutes=1))
    store.pause()

    client = StubClient()
    result = run_tick(cfg(), store=store, client=client, now=NOW, log=quiet)

    assert result.paused is True
    assert client.posted == []


def test_force_ignores_pause_for_explicit_post(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    store.add("https://x/1.jpg", run_at=NOW - timedelta(minutes=1))
    store.pause()

    client = StubClient()
    run_tick(cfg(), store=store, client=client, now=NOW, log=quiet, force=True)
    assert len(client.posted) == 1


def test_temporary_error_keeps_it_queued_then_fails_after_max_attempts(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    item = store.add("https://x/1.jpg", run_at=NOW - timedelta(minutes=1))
    client = StubClient(error=InstagramError("temporary", permanent=False))

    for _ in range(2):
        run_tick(cfg(max_attempts=3), store=store, client=client, now=NOW, log=quiet)
        assert item.status == "queued"

    run_tick(cfg(max_attempts=3), store=store, client=client, now=NOW, log=quiet)
    assert item.status == "failed"
    assert item.attempts == 3


def test_permanent_error_fails_on_first_try(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    item = store.add("https://x/1.jpg", run_at=NOW - timedelta(minutes=1))
    client = StubClient(error=InstagramError("bad token", permanent=True))

    result = run_tick(cfg(), store=store, client=client, now=NOW, log=quiet)
    assert item.status == "failed"
    assert result.failed == [item.id]


def test_respects_remaining_quota(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    for n in range(3):
        store.add(f"https://x/{n}.jpg", run_at=NOW - timedelta(minutes=5))

    client = StubClient(remaining=1)
    result = run_tick(cfg(), store=store, client=client, now=NOW, log=quiet)

    assert len(client.posted) == 1
    assert len(result.published) == 1
    assert len(store.queued()) == 2


def test_dry_run_publishes_nothing(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    item = store.add("https://x/1.jpg", run_at=NOW - timedelta(minutes=1))
    client = StubClient()

    run_tick(cfg(dry_run=True), store=store, client=client, now=NOW, log=quiet)

    assert client.posted == []
    assert item.media_id == "dry-run"


def test_nothing_due_is_a_no_op(tmp_path):
    store = QueueStore(tmp_path / "q.json")
    result = run_tick(cfg(), store=store, client=StubClient(), now=NOW, log=quiet)
    assert result.considered == 0
    assert "Nothing due" in result.summary()
