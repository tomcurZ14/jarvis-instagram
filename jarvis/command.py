"""Parse "jarvis ..." instructions written in a GitHub issue or comment.

Pure functions: no network, no disk. Everything testable in isolation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CMD_PREFIX = re.compile(r"^\s*(?:@?jarvis|hey\s+jarvis)\b[\s,:>-]*", re.IGNORECASE)
RE_POST = re.compile(r"^post\s+(\S+)(?:\s+(.+))?$", re.IGNORECASE)
RE_SCHEDULE_ISO = re.compile(
    r"^schedule\s+(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?Z?)\s+(\S+)(?:\s+(.+))?$",
    re.IGNORECASE,
)
RE_SCHEDULE_REL = re.compile(
    r"^schedule\s+(\+\d+[mhd]|now)\s+(\S+)(?:\s+(.+))?$", re.IGNORECASE
)
RE_CANCEL = re.compile(r"^(?:cancel|delete|remove)\s+(\S+)$", re.IGNORECASE)
RE_DRAFT = re.compile(r"^(?:draft|write|suggest)\s+(.+)$", re.IGNORECASE)
RE_HELP = re.compile(r"^(?:help|\?)$", re.IGNORECASE)
RE_SIMPLE = re.compile(r"^(status|queue|list|pause|resume|help)$", re.IGNORECASE)


@dataclass
class Action:
    kind: str
    args: dict = field(default_factory=dict)


def parse_commands(
    text: str,
    now: datetime,
    tz: ZoneInfo | None = None,
) -> tuple[list[Action], list[str]]:
    """Return (actions, errors). Lines without the Jarvis prefix are ignored."""
    tz = tz or timezone.utc
    actions: list[Action] = []
    errors: list[str] = []

    for raw_line in (text or "").splitlines():
        line = raw_line.strip().strip("*_`#")
        if not line:
            continue
        match = CMD_PREFIX.match(line)
        if not match:
            continue
        body = line[match.end():].strip()
        if not body:
            errors.append("You called me but didn't say what to do. Try `jarvis help`.")
            continue
        try:
            actions.append(_parse_one(body, now, tz))
        except ValueError as exc:
            errors.append(str(exc))
    return actions, errors


def _parse_one(body: str, now: datetime, tz: ZoneInfo) -> Action:
    simple = RE_SIMPLE.match(body)
    if simple:
        word = simple.group(1).lower()
        if word == "list":
            word = "queue"
        return Action(word)

    if RE_HELP.match(body):
        return Action("help")

    post = RE_POST.match(body)
    if post:
        return Action("post", {"image": post.group(1), "caption": _clean_caption(post.group(2) or "")})

    iso = RE_SCHEDULE_ISO.match(body)
    if iso:
        raw_when = f"{iso.group(1)}T{iso.group(2)}"
        return Action(
            "schedule",
            {
                "run_at": parse_when(raw_when, now, tz),
                "image": iso.group(3),
                "caption": _clean_caption(iso.group(4) or ""),
            },
        )

    rel = RE_SCHEDULE_REL.match(body)
    if rel:
        return Action(
            "schedule",
            {
                "run_at": parse_when(rel.group(1), now, tz),
                "image": rel.group(2),
                "caption": _clean_caption(rel.group(3) or ""),
            },
        )

    if RE_CANCEL.match(body):
        return Action("cancel", {"id": RE_CANCEL.match(body).group(1)})  # type: ignore[union-attr]

    if RE_DRAFT.match(body):
        return Action("draft", {"topic": RE_DRAFT.match(body).group(1).strip()})  # type: ignore[union-attr]

    raise ValueError(
        f"I don't know the command `{body.split()[0]}`. Try `jarvis help` for the short list."
    )


def parse_when(raw: str, now: datetime, tz: ZoneInfo = timezone.utc) -> datetime:
    """Accepts `2026-12-10T18:00`, `2026-12-10 18:00`, `2026-12-10`, `+2h`, `now`."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("When should it go out? Try `2026-12-10 18:00` or `+2h`.")

    if text.lower() in {"now", "asap"}:
        return now.astimezone(timezone.utc)

    rel = re.fullmatch(r"\+(\d+)([mhd])", text.lower())
    if rel:
        amount, unit = int(rel.group(1)), rel.group(2)
        delta = {
            "m": timedelta(minutes=amount),
            "h": timedelta(hours=amount),
            "d": timedelta(days=amount),
        }[unit]
        return (now + delta).astimezone(timezone.utc)

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return datetime.strptime(text, "%Y-%m-%d").replace(hour=9, tzinfo=tz).astimezone(timezone.utc)
        except ValueError as exc:
            raise ValueError(f"`{raw}` isn't a real date.") from exc

    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text

    def finish(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=tz)
        return moment.astimezone(timezone.utc)

    try:
        return finish(datetime.fromisoformat(candidate))
    except ValueError:
        pass

    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            moment = datetime.strptime(candidate, fmt)
        except ValueError:
            continue
        return finish(moment)

    raise ValueError(
        f"I couldn't read the time `{raw}`. Use `2026-12-10 18:00`, `+2h`, or `now`."
    )


def _clean_caption(raw: str) -> str:
    return raw.strip().lstrip("|").strip()
