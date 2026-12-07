import json
from datetime import datetime, timedelta, timezone

from jarvis.store import QueueStore

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def make_store(tmp_path):
    return QueueStore(tmp_path / "queue.json")


def test_empty_store_is_empty(tmp_path):
    store = make_store(tmp_path)
    assert store.items == []
    assert store.paused is False
    assert store.due(NOW) == []


def test_add_and_reload_roundtrip(tmp_path):
    store = make_store(tmp_path)
    item = store.add("https://x/a.jpg", "hello", run_at=NOW)
    store.save()

    again = make_store(tmp_path)
    assert len(again.items) == 1
    loaded = again.items[0]
    assert loaded.id == item.id
    assert loaded.image == "https://x/a.jpg"
    assert loaded.caption == "hello"
    assert loaded.status == "queued"


def test_due_only_returns_past_and_queued(tmp_path):
    store = make_store(tmp_path)
    past = store.add("https://x/1.jpg", run_at=NOW - timedelta(minutes=5))
    future = store.add("https://x/2.jpg", run_at=NOW + timedelta(hours=1))
    canceled = store.add("https://x/3.jpg", run_at=NOW - timedelta(minutes=1))
    store.cancel(canceled.id)

    due = store.due(NOW)
    assert [i.id for i in due] == [past.id]
    assert future not in due


def test_publish_and_failure_states(tmp_path):
    store = make_store(tmp_path)
    item = store.add("https://x/a.jpg", run_at=NOW)

    store.record_failure(item, "network", permanent=False, max_attempts=3)
    assert item.status == "queued" and item.attempts == 1

    store.record_failure(item, "network", permanent=False, max_attempts=3)
    store.record_failure(item, "network", permanent=False, max_attempts=3)
    assert item.status == "failed"

    other = store.add("https://x/b.jpg", run_at=NOW)
    store.mark_published(other, "media-1", NOW)
    assert other.status == "published"
    assert other.media_id == "media-1"
    assert other.published_at


def test_permanent_error_fails_immediately(tmp_path):
    store = make_store(tmp_path)
    item = store.add("https://x/a.jpg", run_at=NOW)
    store.record_failure(item, "token expired", permanent=True, max_attempts=3)
    assert item.status == "failed"


def test_cancel_by_prefix(tmp_path):
    store = make_store(tmp_path)
    item = store.add("https://x/a.jpg", run_at=NOW)
    assert store.cancel(item.id[:5]) is item
    assert item.status == "canceled"


def test_pause_persists(tmp_path):
    store = make_store(tmp_path)
    store.pause()
    store.save()
    assert make_store(tmp_path).paused is True


def test_saved_file_is_sorted_and_valid_json(tmp_path):
    store = make_store(tmp_path)
    store.add("https://x/late.jpg", run_at=NOW + timedelta(days=2))
    store.add("https://x/early.jpg", run_at=NOW)
    store.save()

    data = json.loads((tmp_path / "queue.json").read_text())
    assert [row["image"] for row in data["items"]] == ["https://x/early.jpg", "https://x/late.jpg"]
    assert data["items"][0]["run_at"].endswith("Z")
