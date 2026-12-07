import pytest

from jarvis.brain import draft_caption, template_caption
from jarvis.config import Config


def test_template_includes_topic_and_hashtags():
    caption = template_caption("sourdough baking on a Sunday")
    assert "sourdough baking on a sunday" in caption.lower()
    assert "#sourdough" in caption
    assert "#instagram" in caption


def test_styles_differ():
    warm = draft_caption("ceramics", Config(), "warm")
    punchy = draft_caption("ceramics", Config(), "punchy")
    professional = draft_caption("ceramics", Config(), "professional")
    assert len({warm, punchy, professional}) == 3


def test_empty_topic_is_rejected():
    with pytest.raises(ValueError):
        draft_caption("   ")


def test_falls_back_to_template_when_llm_unreachable():
    cfg = Config(llm_base_url="http://127.0.0.1:9", llm_api_key="k", llm_model="m")
    caption = draft_caption("coffee", cfg)
    assert "coffee" in caption.lower()
