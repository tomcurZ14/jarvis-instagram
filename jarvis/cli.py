"""Jarvis's command console: everything you can ask him, plus the CLI entry point."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from . import brain
from .command import Action, parse_commands, parse_when
from .config import Config, ConfigError
from .engine import run_tick
from .instagram import InstagramClient, InstagramError
from .store import QueueStore, utcnow

HELP = """**Jarvis, at your service.** Write one command per line, each starting with `jarvis`.

| Command | What it does |
| --- | --- |
| `jarvis post <image-url> \\| <caption>` | Publish right now |
| `jarvis schedule <when> <image-url> \\| <caption>` | Queue it (e.g. `2026-12-10 18:00` or `+2h`) |
| `jarvis queue` | Show what is waiting |
| `jarvis status` | Account, publishing quota, counts |
| `jarvis draft <topic>` | I write a caption; nothing is posted |
| `jarvis cancel <id>` | Drop a queued post |
| `jarvis pause` / `jarvis resume` | Stop or restart the scheduler |
| `jarvis help` | This list |

The image has to be a **public JPEG URL** (Instagram downloads it). Anything after `|` is the caption.
If your images live in `media/`, just write `media/photo.jpg` and I'll build the URL for you."""


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    cfg = Config.from_env()

    parser = argparse.ArgumentParser(prog="jarvis", description="Instagram publishing agent")
    parser.add_argument("--queue", default=str(Path("content") / "queue.json"), help="path to the queue file")
    sub = parser.add_subparsers(dest="action", required=True)

    sub.add_parser("tick", help="publish everything that is due")
    sub.add_parser("status", help="show account state")
    sub.add_parser("queue", help="show queued posts")
    sub.add_parser("pause")
    sub.add_parser("resume")
    sub.add_parser("media", help="list local image files")
    sub.add_parser("refresh-token", help="get a fresh 60-day access token")
    sub.add_parser("check", help="verify the credentials work")

    add = sub.add_parser("add", help="queue a post")
    add.add_argument("image")
    add.add_argument("--caption", default="")
    add.add_argument("--at", default="now", help="when, e.g. '2026-12-10 18:00' or '+2h'")
    add.add_argument("--alt", default="")

    cancel = sub.add_parser("cancel")
    cancel.add_argument("id")

    draft = sub.add_parser("draft")
    draft.add_argument("topic", nargs="+")
    draft.add_argument("--style", default="warm", choices=list(brain.STYLES))

    command = sub.add_parser("command", help="run the 'jarvis ...' lines in a block of text")
    command.add_argument("--text", default="")
    command.add_argument("--text-file", default="")
    command.add_argument("--reply-file", default="", help="write the reply here (for GitHub comments)")

    args = parser.parse_args(argv)
    store = QueueStore(args.queue)

    try:
        if args.action == "tick":
            result = run_tick(cfg, store=store)
            print(result.summary())
            return 0

        if args.action == "status":
            print(render_status(cfg, store))
            return 0

        if args.action == "queue":
            print(render_queue(cfg, store))
            return 0

        if args.action == "pause":
            store.pause()
            store.save()
            print("Paused. I won't publish anything until you say `jarvis resume`.")
            return 0

        if args.action == "resume":
            store.resume()
            store.save()
            print("Back on. I'll publish anything that is due on the next run.")
            return 0

        if args.action == "add":
            action = Action("schedule", {"image": args.image, "caption": args.caption})
            run_at = parse_when(args.at, utcnow(), cfg.tzinfo)
            print(_execute_schedule(action, cfg, store, run_at, alt_text=args.alt))
            return 0

        if args.action == "cancel":
            print(_execute_cancel(Action("cancel", {"id": args.id}), store))
            return 0

        if args.action == "draft":
            print(brain.draft_caption(" ".join(args.topic), cfg, args.style))
            return 0

        if args.action == "media":
            print(render_media(cfg))
            return 0

        if args.action == "check":
            cfg.require_credentials()
            account = InstagramClient(cfg).account()
            if not account:
                print("The call went through but Instagram returned no account details. Credentials may still be fine.")
                return 0
            print(f"Connected as @{account.get('username', '?')} ({account.get('account_type', 'unknown type')}).")
            return 0

        if args.action == "refresh-token":
            cfg.require_credentials()
            fresh = InstagramClient(cfg).refresh_token()
            token = fresh.get("access_token", "")
            print("Copy this into the IG_ACCESS_TOKEN repository secret. Do not paste it anywhere public.\n")
            print(token)
            print(f"\nValid for about {int(fresh.get('expires_in', 0)) // 86400} days.")
            return 0

        if args.action == "command":
            text = args.text
            if args.text_file:
                text = Path(args.text_file).read_text(encoding="utf-8")
            reply = handle_command(text, cfg, store)
            if args.reply_file:
                Path(args.reply_file).write_text(reply + "\n", encoding="utf-8")
            print(reply)
            return 0

    except (ConfigError, InstagramError) as exc:
        message = str(exc)
        print(message)
        if getattr(args, "action", "") == "command" and getattr(args, "reply_file", ""):
            Path(args.reply_file).write_text(f"⚠️ {message}\n", encoding="utf-8")
        return 1

    parser.print_help()
    return 1


# -- command console ------------------------------------------------------
def handle_command(
    text: str,
    cfg: Config,
    store: QueueStore,
    now: datetime | None = None,
    log: Callable[[str], None] = print,
) -> str:
    now = now or utcnow()
    actions, errors = parse_commands(text, now, cfg.tzinfo)
    lines: list[str] = [f"⚠️ {e}" for e in errors]

    for action in actions:
        try:
            if action.kind == "post":
                lines.append(_execute_post(action, cfg, store, now, log))
            elif action.kind == "schedule":
                run_at = action.args["run_at"]
                lines.append(_execute_schedule(action, cfg, store, run_at))
            elif action.kind == "queue":
                lines.append(render_queue(cfg, store))
            elif action.kind == "status":
                lines.append(render_status(cfg, store))
            elif action.kind == "pause":
                store.pause()
                store.save()
                lines.append("Paused. Nothing goes out until you say `jarvis resume`.")
            elif action.kind == "resume":
                store.resume()
                store.save()
                lines.append("Back on. I'll pick up anything due on the next scheduled run.")
            elif action.kind == "cancel":
                lines.append(_execute_cancel(action, store))
            elif action.kind == "draft":
                caption = brain.draft_caption(action.args["topic"], cfg)
                lines.append(f"Here's a draft — nothing posted yet:\n\n```\n{caption}\n```")
            elif action.kind == "help":
                lines.append(HELP)
            else:
                lines.append(f"⚠️ I don't know how to `{action.kind}`.")
        except (ConfigError, InstagramError, ValueError) as exc:
            lines.append(f"⚠️ {exc}")
            if isinstance(exc, ConfigError):
                break

    if not lines:
        return "I didn't spot a command in that. Each one starts with `jarvis`, e.g. `jarvis status`."
    return "\n\n".join(lines)


def _execute_post(action: Action, cfg: Config, store: QueueStore, now: datetime, log) -> str:
    url = resolve_image(action.args["image"], cfg)
    item = store.add(url, action.args.get("caption", ""), run_at=now, source="issue")
    store.save()

    # An explicit "post" from a human overrides the pause switch on purpose.
    run_tick(cfg, store=store, now=now, log=log, force=True)

    if item.status == "published":
        return f"Posted. **[Open it on Instagram](https://www.instagram.com/)** (media id `{item.media_id}`)."
    if item.status == "failed":
        return f"That one failed and I won't keep retrying it.\n\n> {item.last_error}"
    return f"Queued as `{item.id}`; I'll try again on the next run.\n\n> {item.last_error or 'waiting'}"


def _execute_schedule(action: Action, cfg: Config, store: QueueStore, run_at: datetime, alt_text: str = "") -> str:
    url = resolve_image(action.args["image"], cfg)
    item = store.add(url, action.args.get("caption", ""), run_at=run_at, alt_text=alt_text, source="issue")
    store.save()
    return f"Queued `{item.id}` for **{_fmt(run_at, cfg)}** (your time)."


def _execute_cancel(action: Action, store: QueueStore) -> str:
    item = store.cancel(action.args["id"])
    if not item:
        return f"I couldn't find a queued post called `{action.args['id']}`."
    if item.status != "canceled":
        return f"`{item.id}` was already {item.status}, so there was nothing to cancel."
    store.save()
    return f"Canceled `{item.id}`."


# -- rendering ------------------------------------------------------------
def resolve_image(ref: str, cfg: Config) -> str:
    ref = (ref or "").strip().strip("<>")
    if ref.lower().startswith(("http://", "https://")):
        return ref
    if not cfg.media_base_url:
        raise ValueError(
            "That looks like a local path. Either give me a public image URL, "
            "or set IG_MEDIA_BASE_URL (see SETUP.md) so I can turn `media/photo.jpg` into a link."
        )
    return f"{cfg.media_base_url.rstrip('/')}/{ref.lstrip('./').lstrip('/')}"


def render_status(cfg: Config, store: QueueStore) -> str:
    counts = store.counts()
    lines = [
        f"**State:** {'paused' if store.paused else 'running'}",
        f"**Queue:** {counts.get('queued', 0)} waiting · {counts.get('published', 0)} published · "
        f"{counts.get('failed', 0)} failed · {counts.get('canceled', 0)} canceled",
    ]

    if cfg.has_credentials:
        client = InstagramClient(cfg)
        account = client.account()
        if account.get("username"):
            lines.append(f"**Account:** @{account['username']} ({account.get('account_type', 'unknown')})")
        limit = client.publishing_limit()
        if limit.get("remaining") is not None:
            lines.append(f"**Publishing quota:** {limit['remaining']} of {limit['total']} left in the last 24h")
    else:
        lines.append("**Instagram:** not connected yet (missing IG_USER_ID / IG_ACCESS_TOKEN)")

    upcoming = store.upcoming(5)
    if upcoming:
        lines.append("\n**Next up**")
        for item in upcoming:
            caption = (item.caption or "(no caption)").splitlines()[0][:70]
            lines.append(f"- `{item.id}` · {_fmt(item.run_at_dt, cfg)} · {caption}")
    else:
        lines.append("\nNothing queued.")
    return "\n".join(lines)


def render_queue(cfg: Config, store: QueueStore) -> str:
    upcoming = store.upcoming(20)
    if not upcoming:
        return "Nothing is queued, boss."
    rows = [f"**{len(upcoming)} queued**"]
    for item in upcoming:
        caption = (item.caption or "(no caption)").splitlines()[0][:70]
        rows.append(f"- `{item.id}` · {_fmt(item.run_at_dt, cfg)} · {caption}")
    if store.paused:
        rows.append("\n_Heads up: the scheduler is paused._")
    return "\n".join(rows)


def render_media(cfg: Config) -> str:
    root = Path("media")
    if not root.exists():
        return "There is no `media/` folder yet. Add your JPEGs there and I'll list them."
    files = sorted(p for p in root.glob("*") if p.suffix.lower() in {".jpg", ".jpeg"})
    if not files:
        return "No `.jpg` files in `media/` yet. Instagram only accepts JPEG."
    out = ["**JPEGs I can use** (tap one, then copy its URL with the GitHub link)"]
    for path in files:
        url = ""
        if cfg.media_base_url:
            url = f" `{resolve_image(str(path), cfg)}`"
        out.append(f"- `{path}`{url}")
    ignored = [p.name for p in root.glob("*") if p.suffix.lower() not in {".jpg", ".jpeg"} and p.is_file()]
    if ignored:
        out.append(f"\nSkipping non-JPEG files: {', '.join(ignored)}")
    return "\n".join(out)


def _fmt(moment: datetime, cfg: Config) -> str:
    try:
        local = moment.astimezone(ZoneInfo(cfg.tz))
    except Exception:
        local = moment
    return local.strftime("%a %d %b, %H:%M")


def _load_dotenv(path: str = ".env") -> None:
    """Tiny .env reader so local runs don't need extra packages."""
    file = Path(path)
    if not file.exists():
        return
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


if __name__ == "__main__":
    sys.exit(main())
