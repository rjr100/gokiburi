from datetime import UTC, datetime

import pytest

from gokiburi.config import Settings
from gokiburi.knowledge import AssignmentProgress, ReviewAnswers, SubjectProgress, build_profile
from gokiburi.knowledge_cache import load_profile, summarize_profile
from gokiburi.storage import Assignment, CachedUser, ReviewStatistic, Subject, SyncCache, SyncRun
from gokiburi.sync import SyncService

SYNCED = datetime(2026, 1, 2, tzinfo=UTC)


@pytest.mark.parametrize(("assignment", "state", "srs_stage"), [
    (None, "unlearned", None),
    (AssignmentProgress(0, False), "unlearned", 0),
    (AssignmentProgress(0, True), "unlearned", 0),
    (AssignmentProgress(3, False), "unlearned", 3),
    (AssignmentProgress(5, True, visible=False), "unlearned", None),
    (AssignmentProgress(1, True), "recently_learned", 1),
    (AssignmentProgress(4, True), "recently_learned", 4),
    (AssignmentProgress(5, True), "well_established", 5),
    (AssignmentProgress(9, True), "well_established", 9),
    (AssignmentProgress(10, True), "unlearned", 10),
])
def test_srs_state_boundaries(assignment, state, srs_stage):
    profile = build_profile(
        [SubjectProgress(1, "kanji", "本", 1, assignment=assignment)], version=1, synced_at=SYNCED
    )

    assert profile.items[0].state == state
    assert profile.items[0].srs_stage == srs_stage
    assert ("本" in profile.known_kanji) == (state != "unlearned")


@pytest.mark.parametrize(("subject_type", "state", "meaning", "reading", "expected"), [
    ("vocabulary", 5, ReviewAnswers(7, 3), None, True),
    ("vocabulary", 5, ReviewAnswers(8, 3), None, False),
    ("vocabulary", 1, ReviewAnswers(10, 0), ReviewAnswers(3, 2), True),
    ("vocabulary", 1, ReviewAnswers(1, 2), ReviewAnswers(1, 2), False),
    ("vocabulary", 5, ReviewAnswers(0, 4), None, False),
    ("vocabulary", 5, ReviewAnswers(0, 5), None, True),
    ("vocabulary", 0, ReviewAnswers(0, 10), None, False),
    ("kana_vocabulary", 5, None, ReviewAnswers(0, 5), False),
    ("kana_vocabulary", 5, ReviewAnswers(2, 3), None, True),
    ("kanji", 5, ReviewAnswers(0, 10), None, False),
])
def test_problematic_review_thresholds(subject_type, state, meaning, reading, expected):
    profile = build_profile(
        [SubjectProgress(
            1, subject_type, "あ", 1,
            assignment=AssignmentProgress(state, True), meaning_reviews=meaning, reading_reviews=reading,
        )],
        version=1,
        synced_at=SYNCED,
    )

    assert profile.items[0].problematic is expected


def test_indexes_keep_separate_items_for_homographs_and_respect_visibility():
    started = AssignmentProgress(5, True)
    profile = build_profile([
        SubjectProgress(1, "vocabulary", "人気", 1, readings=("にんき",), assignment=started),
        SubjectProgress(2, "vocabulary", "人気", 2, readings=("ひとけ",)),
        SubjectProgress(3, "vocabulary", "人気", 2, readings=("じんき",), assignment=started, visible=False),
        SubjectProgress(4, "kana_vocabulary", "ｵﾔﾂ", 2, assignment=started),
        SubjectProgress(5, "kanji", "私", 4, assignment=started),
        SubjectProgress(6, "radical", "本", 1, assignment=started),
    ], version=1, synced_at=SYNCED, max_level_granted=3)

    assert [item.subject.subject_id for item in profile.items] == [1, 2, 4, 6]
    assert [item.subject.subject_id for item in profile.vocabulary_by_spelling["人気"]] == [1, 2]
    assert profile.vocabulary_by_reading["ひとけ"][0].state == "unlearned"
    assert profile.vocabulary_by_reading["おやつ"][0].learned
    assert not profile.known_kanji
    with pytest.raises(TypeError):
        profile.vocabulary_by_spelling["人気"] = ()


def test_loads_mock_cache_without_resync_and_keeps_last_successful_version(tmp_path):
    settings = Settings(_env_file=None, wanikani_mode="mock", data_dir=tmp_path)
    cache = SyncCache(tmp_path / "gokiburi-mock.sqlite3")
    try:
        assert load_profile(cache) is None
        synced = SyncService(settings, cache, now=lambda: SYNCED).sync()
        with cache.session() as session, session.begin():
            session.add(SyncRun(
                outcome="failed", kind="incremental", started_at=SYNCED,
                finished_at=SYNCED, error_code="wanikani_unavailable",
            ))

        profile = load_profile(cache)
        summary = summarize_profile(profile, "mock")
        assert summary.profile_version == synced.latest_run.id
        assert summary.synced_at == SYNCED
        assert summary.profile_policy_version == 1
        assert profile.known_kanji == {"本"}
        assert profile.vocabulary_by_spelling["読む"][0].subject.meanings == ("To read",)
        assert profile.vocabulary_by_reading["よむ"][0].problematic
        assert summary.by_subject_type["kana_vocabulary"].unlearned == 1
        assert summary.totals.model_dump() == {
            "total": 4, "known": 2, "unlearned": 2,
            "recently_learned": 1, "well_established": 1, "problematic": 1,
        }
    finally:
        cache.engine.dispose()


def test_cache_honors_hidden_and_inactive_progress_and_granted_level(tmp_path):
    settings = Settings(_env_file=None, wanikani_mode="mock", data_dir=tmp_path)
    cache = SyncCache(tmp_path / "cache.sqlite3")
    try:
        SyncService(settings, cache, now=lambda: SYNCED).sync()
        with cache.session() as session, session.begin():
            session.get(CachedUser, 1).max_level_granted = 2
            session.get(Subject, 1).active = False
            session.get(Subject, 4).level = 3
            session.get(Assignment, 101).active = False
            session.get(ReviewStatistic, 202).hidden = True

        profile = load_profile(cache)
        assert {item.subject.subject_id for item in profile.items} == {2, 3}
        assert not profile.known_kanji
        reading = profile.vocabulary_by_reading["よむ"][0]
        assert reading.state == "recently_learned"
        assert not reading.problematic
    finally:
        cache.engine.dispose()
