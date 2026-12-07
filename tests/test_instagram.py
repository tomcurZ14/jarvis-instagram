import pytest

from jarvis.config import Config
from jarvis.instagram import InstagramClient, InstagramError


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self.responses.pop(0)


def make_client(session, **overrides):
    cfg = Config(ig_user_id="17841", access_token="tok", **overrides)
    return InstagramClient(cfg, session=session, sleep=lambda _s: None)


def test_post_image_walks_container_then_publish():
    session = FakeSession(
        [
            FakeResponse(200, {"id": "container-1"}),
            FakeResponse(200, {"status_code": "IN_PROGRESS", "id": "container-1"}),
            FakeResponse(200, {"status_code": "FINISHED", "id": "container-1"}),
            FakeResponse(200, {"id": "media-9"}),
        ]
    )
    client = make_client(session)

    assert client.post_image("https://x/a.jpg", "caption") == "media-9"

    assert [c["method"] for c in session.calls] == ["POST", "GET", "GET", "POST"]
    assert session.calls[0]["url"].endswith("/v27.0/17841/media")
    assert session.calls[0]["data"]["image_url"] == "https://x/a.jpg"
    assert session.calls[0]["data"]["caption"] == "caption"
    assert session.calls[3]["url"].endswith("/v27.0/17841/media_publish")
    assert session.calls[3]["data"]["creation_id"] == "container-1"


def test_uses_graph_instagram_host_by_default():
    session = FakeSession([FakeResponse(200, {"id": "c"})])
    client = make_client(session)
    client.create_container("https://x/a.jpg")
    assert session.calls[0]["url"].startswith("https://graph.instagram.com/v27.0/")


def test_facebook_login_host_is_configurable():
    session = FakeSession([FakeResponse(200, {"id": "c"})])
    client = make_client(session, api_host="graph.facebook.com", api_version="v23.0")
    client.create_container("https://x/a.jpg")
    assert session.calls[0]["url"].startswith("https://graph.facebook.com/v23.0/")


def test_expired_token_is_permanent_with_a_useful_hint():
    session = FakeSession([FakeResponse(400, {"error": {"code": 190, "message": "Session has expired"}})])
    client = make_client(session)

    with pytest.raises(InstagramError) as caught:
        client.create_container("https://x/a.jpg")
    assert caught.value.permanent is True
    assert "access token" in str(caught.value).lower()


def test_rate_limit_is_retryable():
    session = FakeSession([FakeResponse(400, {"error": {"code": 4, "message": "Application request limit reached"}})])
    client = make_client(session)

    with pytest.raises(InstagramError) as caught:
        client.create_container("https://x/a.jpg")
    assert caught.value.permanent is False


def test_bad_image_is_permanent():
    session = FakeSession([FakeResponse(400, {"error": {"code": 9004, "message": "Media download failed"}})])
    client = make_client(session)

    with pytest.raises(InstagramError) as caught:
        client.create_container("https://x/a.jpg")
    assert caught.value.permanent is True


def test_container_in_error_state_raises():
    session = FakeSession(
        [
            FakeResponse(200, {"id": "c"}),
            FakeResponse(200, {"status_code": "ERROR"}),
        ]
    )
    client = make_client(session)

    with pytest.raises(InstagramError) as caught:
        client.post_image("https://x/a.jpg")
    assert caught.value.permanent is True


def test_wait_times_out_instead_of_hanging():
    session = FakeSession(
        [
            FakeResponse(200, {"id": "c"}),
            FakeResponse(200, {"status_code": "IN_PROGRESS"}),
        ]
    )
    client = make_client(session)

    with pytest.raises(InstagramError) as caught:
        client.wait_until_ready("c", timeout=0)
    assert caught.value.permanent is False


def test_publishing_limit_parsing():
    session = FakeSession(
        [FakeResponse(200, {"data": [{"quota_usage": 3, "config": {"quota_total": 100}}]})]
    )
    assert make_client(session).publishing_limit() == {"total": 100, "used": 3, "remaining": 97}


def test_publishing_limit_is_optional():
    session = FakeSession([FakeResponse(400, {"error": {"code": 100, "message": "nope"}})])
    assert make_client(session).publishing_limit() == {}


def test_missing_container_id_is_an_error():
    session = FakeSession([FakeResponse(200, {})])
    with pytest.raises(InstagramError):
        make_client(session).create_container("https://x/a.jpg")
