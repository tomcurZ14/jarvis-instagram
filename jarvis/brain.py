"""Caption drafting.

Two modes:
  * An optional OpenAI-compatible endpoint, if LLM_BASE_URL / LLM_API_KEY are set.
  * Otherwise a deterministic template, so the tool always works with zero extras.

Nothing here invents facts about your business. The LLM prompt forbids it too.
"""

from __future__ import annotations

import json
import re
import urllib.request

from .config import Config

HASHTAG_STOPWORDS = {
    "a", "an", "and", "at", "for", "from", "in", "is", "it", "my", "of", "on",
    "or", "our", "the", "to", "with", "your", "today", "new", "now",
}

STYLES = ("warm", "punchy", "professional")

SYSTEM_PROMPT = (
    "You write Instagram captions. Rules: one short hook line, two or three short "
    "sentences, one call to action, then 5 to 8 relevant hashtags on the final line. "
    "Under 120 words. Plain language, no emoji spam (three at most). "
    "Never invent prices, dates, awards, health claims or facts you were not given. "
    "If you do not know a detail, leave it out. Return only the caption."
)


def draft_caption(topic: str, cfg: Config | None = None, style: str = "warm") -> str:
    topic = (topic or "").strip()
    if not topic:
        raise ValueError("Give me a topic and I'll write something, boss.")
    cfg = cfg or Config()
    if cfg.llm_base_url and cfg.llm_api_key:
        try:
            return _llm_caption(topic, cfg, style)
        except Exception:
            pass  # fall back to the template rather than fail the command
    return template_caption(topic, style)


def template_caption(topic: str, style: str = "warm") -> str:
    topic = topic.strip().rstrip(".")
    hashtags = " ".join(sorted(_hashtags(topic)))
    if style == "punchy":
        hook = f"{topic}. That's it."
        body = "Short version: this is the part worth stopping for.\n\nSave it. Send it to someone who needs it."
    elif style == "professional":
        hook = f"A closer look at {topic.lower()}."
        body = (
            "A few things we keep coming back to, and why they matter.\n\n"
            "Tell us what you'd add."
        )
    else:
        hook = f"Something worth sharing: {topic.lower()}."
        body = (
            "This is the kind of thing that is easy to scroll past and hard to forget.\n\n"
            "If it lands with you, say so in the comments."
        )
    return f"{hook}\n\n{body}\n\n{hashtags}".strip()


def _hashtags(topic: str, limit: int = 7) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9']+", topic.lower())
    tags = {f"#{w}" for w in words if len(w) > 2 and w not in HASHTAG_STOPWORDS}
    tags = set(list(tags)[:limit])
    tags.add("#instagram")
    return sorted(tags)


def _llm_caption(topic: str, cfg: Config, style: str) -> str:
    url = f"{cfg.llm_base_url}/chat/completions"
    payload = {
        "model": cfg.llm_model or "gpt-4o-mini",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Style: {style}. Topic: {topic}"},
        ],
        "temperature": 0.7,
        "max_tokens": 320,
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg.llm_api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        body = json.loads(response.read().decode("utf-8"))
    text = body["choices"][0]["message"]["content"].strip()
    if not text:
        raise ValueError("empty completion")
    return text
