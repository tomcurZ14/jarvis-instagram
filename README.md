# Jarvis — an Instagram agent that lives in GitHub

Jarvis wakes up every 15 minutes inside GitHub Actions, checks a queue you control,
and publishes due posts to your Instagram account through **Meta's official API**.
You talk to him by opening an issue. He answers in a comment.

How a post travels:

1. You open an issue: `jarvis schedule 2026-12-10 18:00 media/x.jpg | caption`
2. The `commands` workflow parses it and commits it to `content/queue.json`
3. The `publish` workflow wakes up every 15 minutes and posts whatever is due
4. Jarvis comments back on the issue with what happened

No server to rent, no database, no monthly bill. GitHub runs it for free.

**Setup takes about 20 minutes, and one step can only be done by you:** getting an
access token from Meta. Follow [SETUP.md](SETUP.md).

---

## What he does

| You write (in an issue or comment) | He does |
| --- | --- |
| `jarvis post IMAGE \| CAPTION` | Publishes immediately |
| `jarvis schedule WHEN IMAGE \| CAPTION` | Queues it for later |
| `jarvis queue` | Lists what is waiting |
| `jarvis status` | Account, remaining quota, counts, next posts |
| `jarvis draft TOPIC` | Writes a caption, posts nothing |
| `jarvis cancel ID` | Drops a queued post |
| `jarvis pause` / `jarvis resume` | Stops / restarts the scheduler |
| `jarvis help` | The short list |

`WHEN` accepts `2026-12-10 18:00`, `2026-12-10T18:00Z`, `2026-12-10` (9am), `+2h`, or `now`.

Images: a **public JPEG URL**, or a path like `media/photo.jpg` (Jarvis builds the
Pages URL for you). Instagram downloads the file itself, so it must be publicly
reachable and JPEG.

You can put several `jarvis ...` lines in one issue. Anything that isn't a command is
ignored, so you can write a normal description around them.
