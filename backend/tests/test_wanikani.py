import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from importlib.resources import files

import httpx
import pytest

from gokiburi.sync_errors import SyncError
from gokiburi.wanikani import API_ORIGIN, API_REVISION, WaniKaniClient

STAMP = datetime(2026, 1, 2, tzinfo=UTC)
SUBJECTS_URL = f"{API_ORIGIN}/v2/subjects"


def load_fixture() -> dict:
    return json.loads(files("gokiburi").joinpath("fixtures/wanikani.json").read_text(encoding="utf-8"))


def page(data: list[dict], *, total: int, next_url: str | None = None) -> httpx.Response:
    return httpx.Response(200, json={
        "object": "collection",
        "pages": {"next_url": next_url},
        "total_count": total,
        "data": data,
    })


def test_paginates_an_empty_page_with_revision_and_updated_after():
    subjects = load_fixture()["subjects"]
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer fake-read-only-token"
        assert request.headers["Wanikani-Revision"] == API_REVISION
        assert request.url.params["updated_after"] == "2026-01-02T00:00:00Z"
        next_url = str(request.url.copy_merge_params({"page_after_id": "2"}))
        if "page_after_id" not in request.url.params:
            return page([], total=1, next_url=next_url)
        return page([subjects[2]], total=1)

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        records = WaniKaniClient(http, "fake-read-only-token").get_subjects(STAMP)

    assert [row.id for row in records] == [3]
    assert len(calls) == 2


@pytest.mark.parametrize("next_url", [
    f"{SUBJECTS_URL}",
    "https://example.test/v2/subjects",
    "http://api.wanikani.com/v2/subjects",
    "https://api.wanikani.com:444/v2/subjects",
    "https://someone@api.wanikani.com/v2/subjects",
    f"{API_ORIGIN}/v2/assignments",
    f"{API_ORIGIN}/v2/%73ubjects",
])
def test_rejects_repeated_or_unexpected_page_links(next_url):
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return page([], total=0, next_url=next_url)

    with httpx.Client(transport=httpx.MockTransport(handle)) as http, pytest.raises(SyncError) as error:
        WaniKaniClient(http, "fake-read-only-token").get_subjects(None)

    assert error.value.code == "wanikani_invalid_response"
    assert len(calls) == 1


def test_rejects_truncated_collection():
    transport = httpx.MockTransport(lambda request: page([], total=2))
    with httpx.Client(transport=transport) as http, pytest.raises(SyncError) as error:
        WaniKaniClient(http, None).get_subjects(None)

    assert error.value.code == "wanikani_invalid_response"


@pytest.mark.parametrize(("status", "code"), [
    (302, "wanikani_invalid_response"),
    (401, "wanikani_unauthorized"),
    (403, "wanikani_forbidden"),
])
def test_does_not_follow_redirects_or_retry_permanent_errors(status, code):
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url)
        return httpx.Response(status, headers={"Location": "https://example.test/private"}, text="private response")

    with httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True) as http:
        with pytest.raises(SyncError) as error:
            WaniKaniClient(http, "fake-read-only-token").get_user()

    assert error.value.code == code
    assert "private response" not in str(error.value)
    assert calls == [httpx.URL(f"{API_ORIGIN}/v2/user")]


class Clock:
    def __init__(self):
        self.delays: list[float] = []

    def monotonic(self) -> float:
        return sum(self.delays)

    def now(self) -> datetime:
        return STAMP + timedelta(seconds=self.monotonic())

    def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)


def test_retries_with_retry_after_reset_header_and_backoff():
    clock = Clock()
    responses = iter([
        httpx.Response(429, headers={"Retry-After": "2"}),
        httpx.Response(429, headers={"RateLimit-Reset": str(STAMP.timestamp() + 5)}),
        httpx.Response(503),
        httpx.Response(200, json=load_fixture()["user"]),
    ])
    transport = httpx.MockTransport(lambda request: next(responses))
    with httpx.Client(transport=transport) as http:
        client = WaniKaniClient(http, None, monotonic=clock.monotonic, sleep=clock.sleep, now=clock.now)
        assert client.get_user().data.username == "mock-reader"

    assert clock.delays == [2, 3, 4]


def test_reports_long_rate_limit_without_waiting_past_sync_budget():
    clock = Clock()
    retry_time = format_datetime(STAMP + timedelta(minutes=5), usegmt=True)
    transport = httpx.MockTransport(lambda request: httpx.Response(429, headers={"Retry-After": retry_time}))
    with httpx.Client(transport=transport) as http, pytest.raises(SyncError) as error:
        WaniKaniClient(http, None, monotonic=clock.monotonic, sleep=clock.sleep, now=clock.now).get_user()

    assert error.value.code == "wanikani_rate_limited"
    assert error.value.retry_after == 300
    assert not clock.delays


def test_bounds_retries_on_transport_failures():
    clock = Clock()

    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("upstream timeout", request=request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as http, pytest.raises(SyncError) as error:
        WaniKaniClient(http, None, monotonic=clock.monotonic, sleep=clock.sleep).get_user()

    assert error.value.code == "wanikani_unavailable"
    assert clock.delays == [1, 2, 4]
