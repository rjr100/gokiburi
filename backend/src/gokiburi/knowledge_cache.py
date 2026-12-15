import logging
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from gokiburi.config import SourceMode
from gokiburi.knowledge import (
    PROFILE_POLICY_VERSION,
    SUBJECT_TYPES,
    AssignmentProgress,
    KnowledgeProfile,
    ReviewAnswers,
    SubjectProgress,
    build_profile,
)
from gokiburi.storage import Assignment, CachedUser, ReviewStatistic, Subject, SyncCache, SyncRun
from gokiburi.sync_errors import SyncError
from gokiburi.wanikani_models import SubjectType

logger = logging.getLogger(__name__)


class KnowledgeCounts(BaseModel):
    total: int = 0
    known: int = 0
    unlearned: int = 0
    recently_learned: int = 0
    well_established: int = 0
    problematic: int = 0


class KnowledgeSummary(BaseModel):
    source: SourceMode
    profile_version: int
    profile_policy_version: int
    synced_at: datetime
    by_subject_type: dict[SubjectType, KnowledgeCounts]
    totals: KnowledgeCounts


def summarize_profile(profile: KnowledgeProfile, source: SourceMode) -> KnowledgeSummary:
    by_type = {subject_type: KnowledgeCounts() for subject_type in SUBJECT_TYPES}
    totals = KnowledgeCounts()
    for item in profile.items:
        for counts in (by_type[item.subject.subject_type], totals):
            counts.total += 1
            counts.known += item.learned
            counts.unlearned += item.state == "unlearned"
            counts.recently_learned += item.state == "recently_learned"
            counts.well_established += item.state == "well_established"
            counts.problematic += item.problematic

    return KnowledgeSummary(
        source=source,
        profile_version=profile.version,
        profile_policy_version=PROFILE_POLICY_VERSION,
        synced_at=profile.synced_at,
        by_subject_type=by_type,
        totals=totals,
    )


def load_profile(cache: SyncCache) -> KnowledgeProfile | None:
    try:
        with cache.session() as session:
            run = session.scalar(
                select(SyncRun).where(SyncRun.outcome == "succeeded").order_by(SyncRun.id.desc()).limit(1)
            )
            user = session.get(CachedUser, 1)
            if run is None or user is None:
                return None

            rows = session.execute(
                select(Subject, Assignment, ReviewStatistic)
                .outerjoin(Assignment, Assignment.subject_id == Subject.id)
                .outerjoin(ReviewStatistic, ReviewStatistic.subject_id == Subject.id)
                .order_by(Subject.id)
            )
            subjects = [
                subject_progress(subject, assignment, reviews)
                for subject, assignment, reviews in rows
            ]
            version, synced_at, max_level = run.id, run.finished_at, user.max_level_granted
    except (OSError, SQLAlchemyError) as error:
        logger.error("Unable to load the cached knowledge profile (%s)", type(error).__name__)
        raise SyncError("sync_cache_unavailable") from None

    return build_profile(subjects, version=version, synced_at=synced_at, max_level_granted=max_level)


def subject_progress(
    subject: Subject, assignment: Assignment | None, reviews: ReviewStatistic | None
) -> SubjectProgress:
    assignment_progress = (
        AssignmentProgress(assignment.srs_stage, assignment.started_at is not None, assignment.active and not assignment.hidden)
        if assignment is not None else None
    )
    if reviews is not None and (reviews.hidden or not reviews.active):
        reviews = None

    return SubjectProgress(
        subject_id=subject.id,
        subject_type=subject.subject_type,
        characters=subject.characters,
        level=subject.level,
        meanings=tuple(entry["meaning"] for entry in subject.meanings if entry["accepted_answer"]),
        readings=tuple(entry["reading"] for entry in subject.readings if entry["accepted_answer"]),
        assignment=assignment_progress,
        meaning_reviews=ReviewAnswers(reviews.meaning_correct, reviews.meaning_incorrect) if reviews else None,
        reading_reviews=ReviewAnswers(reviews.reading_correct, reviews.reading_incorrect) if reviews else None,
        visible=subject.active and subject.hidden_at is None,
    )
