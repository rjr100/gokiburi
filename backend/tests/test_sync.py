import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from threading import Event

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from gokiburi.config import Settings
from gokiburi.storage import Assignment, CachedUser, ReviewStatistic, Subject, SyncCache, SyncCursor
from gokiburi.sync import SyncService
from gokiburi.sync_errors import SyncError

START = datetime(2026, 1, 1, tzinfo=UTC)


class WaniKaniFixture:
    def __init__(self):
        self.data = json.loads(files("gokiburi").joinpath("fixtures/wanikani.json").read_text(encoding="utf-8"))
        self.requests: list[httpx.URL] = []
        self.fail_final_page = False

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.url)
        assert request.method == "GET"
        name = request.url.path.removeprefix("/v2/")
        if name == "user":
            return httpx.Response(200, json=self.data[name])
        params = request.url.params
        after = int(params.get("page_after_id", "0"))
        if name == "review_statistics" and after and self.fail_final_page:
            return httpx.Response(200, content=b"invalid response")
        records = self.data[name]
        if "updated_after" in params:
            since = datetime.fromisoformat(params["updated_after"])
            records = [row for row in records if datetime.fromisoformat(row["data_updated_at"]) > since]
        remaining = [row for row in records if row["id"] > after]
        next_url = (
            str(request.url.copy_merge_params({"page_after_id": remaining[1]["id"]}))
            if len(remaining) > 2
            else None
        )
        return httpx.Response(200, json={
            "object": "collection",
            "pages": {"next_url": next_url},
            "data": remaining[:2],
            "total_count": len(records),
        })


@pytest.fixture
def sync_setup(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path, wanikani_mode="mock")
    cache = SyncCache(tmp_path / "gokiburi-mock.sqlite3")
    upstream = WaniKaniFixture()
    transport = httpx.MockTransport(upstream.respond)
    times = iter(START + timedelta(seconds=tick) for tick in range(0, 3600, 15))
    service = SyncService(settings, cache, transport=transport, now=lambda: next(times))
    yield service, cache, upstream, settings
    cache.engine.dispose()


def test_full_sync_loads_all_pages_and_preserves_hidden_and_kana_records(sync_setup):
    service, cache, upstream, _ = sync_setup
    assert service.status().last_success_at is None
    result = service.sync()

    assert result.latest_run.kind == "full"
    assert result.latest_run.counts.model_dump() == {
        "subjects": 5, "assignments": 4, "review_statistics": 3,
    }
    assert result.user.model_dump() == {"username": "mock-reader", "level": 2}
    assert sum(url.path == "/v2/subjects" for url in upstream.requests) == 3
    with cache.session() as session:
        assert session.get(CachedUser, 1).max_level_granted == 3
        assert session.get(Subject, 1).characters is None
        assert session.get(Subject, 2).readings[1]["accepted_answer"] is False
        assert session.get(Subject, 4).subject_type == "kana_vocabulary"
        assert session.get(Subject, 5).hidden_at is not None
        assert session.get(Assignment, 103).started_at is None
        assert session.get(Assignment, 104).hidden is True
        assert session.get(ReviewStatistic, 202).meaning_incorrect == 3
        assert session.get(ReviewStatistic, 203).hidden is True
        assert session.get(SyncCursor, "subjects").updated_after == START
        assert session.connection().exec_driver_sql("PRAGMA user_version").scalar_one() == 1


def test_incremental_sync_applies_updates_and_does_not_duplicate_or_regress(sync_setup):
    service, cache, upstream, _ = sync_setup
    service.sync()
    upstream.requests.clear()
    assignment = upstream.data["assignments"][1]
    assignment["data_updated_at"] = (START + timedelta(seconds=10)).isoformat()
    assignment["data"]["srs_stage"] = 4
    result = service.sync()

    assert result.latest_run.kind == "incremental"
    assert result.latest_run.counts.model_dump() == {
        "subjects": 0, "assignments": 1, "review_statistics": 0,
    }
    for request in upstream.requests[1:]:
        assert request.params["updated_after"] == "2025-12-31T23:59:00Z"

    assignment["data_updated_at"] = (START + timedelta(seconds=5)).isoformat()
    assignment["data"]["srs_stage"] = 3
    service.sync()
    with cache.session() as session:
        assert session.get(Assignment, 102).srs_stage == 4
        assert session.scalar(select(func.count()).select_from(Assignment)) == 4
        assert session.get(SyncCursor, "assignments").updated_after == START + timedelta(seconds=60)


def test_recreated_progress_keeps_one_assignment_per_subject(sync_setup):
    service, cache, upstream, _ = sync_setup
    service.sync()
    assignment = upstream.data["assignments"].pop(1)
    assignment["id"] = 105
    assignment["data_updated_at"] = START.isoformat()
    assignment["data"]["srs_stage"] = 1
    upstream.data["assignments"].append(assignment)

    service.sync()
    with cache.session() as session:
        assert session.get(Assignment, 102) is None
        assert session.get(Assignment, 105).subject_id == 3
        assert session.get(Assignment, 105).srs_stage == 1
        assert session.scalar(select(func.count()).select_from(Assignment)) == 4


def test_failed_final_page_preserves_the_cache_and_cursor_after_restart(sync_setup):
    service, cache, upstream, settings = sync_setup
    initial = service.sync()
    upstream.data["assignments"][1]["data"]["srs_stage"] = 6
    upstream.data["assignments"][1]["data_updated_at"] = START.isoformat()
    upstream.fail_final_page = True

    with pytest.raises(SyncError) as error:
        service.sync(full=True)
    assert error.value.code == "wanikani_invalid_response"

    cache.engine.dispose()
    reopened = SyncCache(cache.path)
    try:
        status = SyncService(settings, reopened).status()
        assert status.last_success_at == initial.last_success_at
        assert status.latest_run.outcome == "failed"
        assert status.latest_run.error.code == "wanikani_invalid_response"
        with reopened.session() as session:
            assert session.get(Assignment, 102).srs_stage == 2
            assert session.get(SyncCursor, "assignments").sync_run_id == initial.latest_run.id
    finally:
        reopened.engine.dispose()

    upstream.fail_final_page = False
    assert service.sync().latest_run.outcome == "succeeded"
    with cache.session() as session:
        assert session.get(Assignment, 102).srs_stage == 6


def test_write_failure_rolls_back_earlier_writes_and_cursors(sync_setup):
    service, cache, upstream, _ = sync_setup
    service.sync()
    with cache.engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TRIGGER reject_review_update BEFORE UPDATE ON review_statistics
            BEGIN SELECT RAISE(ABORT, 'fixture write failure'); END
        """)
    upstream.data["assignments"][1]["data"].update(srs_stage=6)
    upstream.data["assignments"][1]["data_updated_at"] = START.isoformat()
    upstream.data["review_statistics"][0]["data"].update(meaning_correct=9)
    upstream.data["review_statistics"][0]["data_updated_at"] = START.isoformat()

    with pytest.raises(SyncError) as error:
        service.sync()

    assert error.value.code == "sync_cache_unavailable"
    assert "fixture write failure" not in str(error.value)
    with cache.session() as session:
        assert session.get(Assignment, 102).srs_stage == 2
        assert session.get(ReviewStatistic, 201).meaning_correct == 7
        assert session.get(SyncCursor, "assignments").updated_after == START
    assert service.status().latest_run.error.code == "sync_cache_unavailable"


def test_full_refresh_marks_removed_records_inactive_and_can_restore_them(sync_setup):
    service, cache, upstream, _ = sync_setup
    service.sync()
    subject = upstream.data["subjects"].pop()
    assignment = upstream.data["assignments"].pop()
    review_statistic = upstream.data["review_statistics"].pop()

    service.sync()
    with cache.session() as session:
        assert session.get(Subject, 5).active is True

    service.sync(full=True)
    with cache.session() as session:
        assert session.get(Subject, 5).active is False
        assert session.get(Assignment, 104).active is False
        assert session.get(ReviewStatistic, 203).active is False

    upstream.data["subjects"].append(subject)
    upstream.data["assignments"].append(assignment)
    upstream.data["review_statistics"].append(review_statistic)
    service.sync(full=True)
    with cache.session() as session:
        assert session.get(Subject, 5).active is True
        assert session.get(Assignment, 104).active is True
        assert session.get(ReviewStatistic, 203).active is True


def test_rejects_different_account_before_fetching_collections(sync_setup):
    service, cache, upstream, _ = sync_setup
    original = service.sync()
    upstream.requests.clear()
    upstream.data["user"]["data"]["id"] = "different-account"

    with pytest.raises(SyncError) as error:
        service.sync(full=True)
    assert error.value.code == "wanikani_account_mismatch"
    assert [url.path for url in upstream.requests] == ["/v2/user"]
    assert service.status().last_success_at == original.last_success_at
    with cache.session() as session:
        assert session.get(CachedUser, 1).upstream_id != "different-account"


def test_rejects_progress_with_unresolved_subject_links(sync_setup):
    service, cache, upstream, _ = sync_setup
    upstream.data["assignments"][0]["data"]["subject_id"] = 5000

    with pytest.raises(SyncError) as error:
        service.sync()
    assert error.value.code == "wanikani_invalid_response"
    with cache.session() as session:
        assert session.get(CachedUser, 1) is None
        assert session.get(SyncCursor, "assignments") is None


def test_foreign_keys_are_enforced(sync_setup):
    _, cache, _, _ = sync_setup
    with pytest.raises(IntegrityError), cache.session() as session, session.begin():
        session.add(Assignment(
            id=1000, subject_id=2000, subject_type="kanji", srs_stage=0,
            hidden=False, active=True, updated_at=START,
        ))


def test_rejects_a_newer_schema_without_modifying_it(sync_setup):
    _, cache, _, settings = sync_setup
    with cache.engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA user_version=9")

    with pytest.raises(SyncError) as error:
        SyncService(settings, cache).sync()

    assert error.value.code == "sync_cache_version_unsupported"
    with cache.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA user_version").scalar_one() == 9


def test_live_mode_requires_a_token_and_uses_it_for_gets(sync_setup):
    _, cache, upstream, settings = sync_setup
    live_settings = settings.model_copy(update={"wanikani_mode": "live", "wanikani_api_token": None})

    def authenticate(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer fixture-token"
        return upstream.respond(request)

    transport = httpx.MockTransport(authenticate)
    with pytest.raises(SyncError) as error:
        SyncService(live_settings, cache, transport=transport).sync()
    assert error.value.code == "wanikani_token_missing"
    assert not upstream.requests

    live_settings.wanikani_api_token = SecretStr("fixture-token")
    result = SyncService(live_settings, cache, transport=transport, now=lambda: START).sync()
    assert result.source == "live"
    assert result.latest_run.outcome == "succeeded"
    assert "fixture-token" not in result.model_dump_json()


def test_concurrent_sync_keeps_status_readable_and_rejects_duplicate(sync_setup):
    _, cache, upstream, settings = sync_setup
    started = Event()
    proceed = Event()

    def block_user_request(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v2/user":
            started.set()
            assert proceed.wait(5)
        return upstream.respond(request)

    service = SyncService(settings, cache, transport=httpx.MockTransport(block_user_request))
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(service.sync)
        try:
            assert started.wait(5)
            assert service.status().state == "running"
            with pytest.raises(SyncError) as error:
                service.sync()
            assert error.value.code == "sync_in_progress"
        finally:
            proceed.set()
        assert first.result(timeout=5).latest_run.outcome == "succeeded"
    assert service.status().state == "idle"
