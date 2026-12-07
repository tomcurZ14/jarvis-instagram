from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from jarvis.command import parse_commands, parse_when

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
TZ = ZoneInfo("UTC")


def test_ignores_prose_and_parses_command():
    text = "Hey, this is a note.\n\njarvis post https://example.com/a.jpg | Two words, one photo.\nthanks!"
    actions, errors = parse_commands(text, NOW, TZ)
    assert errors == []
    assert len(actions) == 1
    assert actions[0].kind == "post"
    assert actions[0].args["image"] == "https://example.com/a.jpg"
    assert actions[0].args["caption"] == "Two words, one photo."


def test_prefix_variants():
    for line in ("jarvis status", "Jarvis status", "@jarvis status", "hey jarvis status", "## jarvis status"):
        actions, _ = parse_commands(line, NOW, TZ)
        assert [a.kind for a in actions] == ["status"], line


def test_schedule_with_iso_datetime():
    actions, errors = parse_commands("jarvis schedule 2026-12-10 18:30 media/x.jpg | hello", NOW, TZ)
    assert errors == []
    action = actions[0]
    assert action.kind == "schedule"
    assert action.args["image"] == "media/x.jpg"
    assert action.args["caption"] == "hello"
    assert action.args["run_at"] == datetime(2026, 12, 10, 18, 30, tzinfo=timezone.utc)


def test_schedule_relative():
    actions, _ = parse_commands("jarvis schedule +2h https://x/y.jpg", NOW, TZ)
    assert actions[0].args["run_at"] == datetime(2026, 12, 7, 14, 0, tzinfo=timezone.utc)


def test_schedule_without_caption():
    actions, _ = parse_commands("jarvis schedule now https://x/y.jpg", NOW, TZ)
    assert actions[0].args["caption"] == ""


def test_multiple_commands_one_issue():
    text = "jarvis pause\njarvis queue\njarvis cancel p2026"
    actions, errors = parse_commands(text, NOW, TZ)
    assert errors == []
    assert [a.kind for a in actions] == ["pause", "queue", "cancel"]


def test_unknown_command_is_reported_not_crashing():
    actions, errors = parse_commands("jarvis teleport my account", NOW, TZ)
    assert actions == []
    assert "don't know the command" in errors[0]


def test_bare_jarvis():
    _, errors = parse_commands("jarvis", NOW, TZ)
    assert errors and "didn't say what to do" in errors[0]


def test_timezone_is_local_then_converted():
    actions, _ = parse_commands(
        "jarvis schedule 2026-12-10 18:00 https://x/y.jpg",
        NOW,
        ZoneInfo("Europe/London"),
    )
    # December in London is UTC+0.
    assert actions[0].args["run_at"].hour == 18


def test_parse_when_rejects_nonsense():
    with pytest.raises(ValueError):
        parse_when("sometime next week", NOW, TZ)


def test_parse_when_bare_date_defaults_to_9am():
    assert parse_when("2026-12-10", NOW, TZ) == datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
