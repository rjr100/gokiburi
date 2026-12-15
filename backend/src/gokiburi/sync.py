import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import chain
from threading import Lock
from typing import Literal

import httpx
from pydantic import BaseModel, StrictBool
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from gokiburi.config import Settings, SourceMode
from gokiburi.storage import (
    Assignment,
    CachedUser,
    ReviewStatistic,
    Subject,
    SyncCache,
    SyncCursor,
    SyncRun,
    save_collection,
)
from gokiburi.sync_errors import SyncError, SyncErrorDetail
from gokiburi.wanikani import WaniKaniClient
from gokiburi.wanikani_fixture import fixture_transport
from gokiburi.wanikani_models import (
    COLLECTIONS,
    AssignmentResource,
    ReviewStatisticResource,
    SubjectResource,
    UserResource,
)

logger = logging.getLogger(__name__)
CURSOR_OVERLAP = timedelta(minutes=1)
SyncKind = Literal["full", "incremental"]


class SyncRequest(BaseModel):
    full: StrictBool = False


class CollectionCounts(BaseModel):
    subjects: int
    assignments: int
    review_statistics: int


class SyncRunSummary(BaseModel):
    id: int
    kind: SyncKind
    outcome: Literal["succeeded", "failed"]
    started_at: datetime
    finished_at: datetime
    counts: CollectionCounts | None
    error: SyncErrorDetail | None

    @classmethod
    def from_run(cls, run: SyncRun) -> "SyncRunSummary":
        return cls(
            id=run.id,
            kind=run.kind,
            outcome=run.outcome,
            started_at=run.started_at,
            finished_at=run.finished_at,
            counts=CollectionCounts.model_validate(run.counts) if run.counts is not None else None,
            error=SyncErrorDetail.from_code(run.error_code) if run.error_code is not None else None,
        )


class UserSummary(BaseModel):
    username: str
    level: int


class SyncStatus(BaseModel):
    source: SourceMode
    state: Literal["idle", "running"]
    last_success_at: datetime | None
    latest_run: SyncRunSummary | None
    user: UserSummary | None


@dataclass
class WaniKaniData:
    user: UserResource
    subjects: list[SubjectResource]
    assignments: list[AssignmentResource]
    review_statistics: list[ReviewStatisticResource]


class SyncService:
    def __init__(
        self,
        settings: Settings,
        cache: SyncCache,
        *,
        transport: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._settings = settings
        self._cache = cache
        self._transport = transport
        self._now = now
        self._sync_lock = Lock()

    def status(self) -> SyncStatus:
        state = "running" if self._sync_lock.locked() else "idle"
        try:
            with self._cache.session() as session:
                latest_run = session.scalar(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))
                last_success_at = session.scalar(
                    select(SyncRun.finished_at)
                    .where(SyncRun.outcome == "succeeded")
                    .order_by(SyncRun.id.desc())
                    .limit(1)
                )
                user = session.get(CachedUser, 1)
                return SyncStatus(
                    source=self._settings.wanikani_mode,
                    state=state,
                    last_success_at=last_success_at,
                    latest_run=SyncRunSummary.from_run(latest_run) if latest_run else None,
                    user=UserSummary(username=user.username, level=user.level) if user else None,
                )
        except (OSError, SQLAlchemyError) as error:
            logger.error("Unable to read the WaniKani cache (%s)", type(error).__name__)
            raise SyncError("sync_cache_unavailable") from None

    def sync(self, *, full: bool = False) -> SyncStatus:
        if not self._sync_lock.acquire(blocking=False):
            raise SyncError("sync_in_progress")

        try:
            return self._run(full)
        finally:
            self._sync_lock.release()

    def _run(self, full: bool) -> SyncStatus:
        started_at = self._now()
        kind: SyncKind = "full"
        try:
            with self._cache.session() as session:
                account = session.get(CachedUser, 1)
                account_id = account.upstream_id if account is not None else None
                cursors = {row.collection: row.updated_after for row in session.scalars(select(SyncCursor))}
            full = full or any(name not in cursors for name in COLLECTIONS)
            kind = "full" if full else "incremental"
            since = {} if full else {name: cursors[name] - CURSOR_OVERLAP for name in COLLECTIONS}
            data = self._fetch(account_id, since)
            self._validate_subject_links(data)
            return self._save(data, kind, started_at)
        except SyncError as error:
            self._record_failure(kind, started_at, error)
            raise
        except (OSError, SQLAlchemyError) as error:
            logger.error("Unable to save the WaniKani cache (%s)", type(error).__name__)
            failure = SyncError("sync_cache_unavailable")
            self._record_failure(kind, started_at, failure)
            raise failure from None

    def _fetch(self, account_id: str | None, since: dict[str, datetime]) -> WaniKaniData:
        transport = self._transport
        token = None
        if self._settings.wanikani_mode == "live":
            secret = self._settings.wanikani_api_token
            token = secret.get_secret_value().strip() if secret is not None else ""
            if not token:
                raise SyncError("wanikani_token_missing")
            if any(not (33 <= ord(character) <= 126) for character in token):
                raise SyncError("wanikani_unauthorized")
        elif transport is None:
            transport = fixture_transport()

        with httpx.Client(transport=transport, follow_redirects=False) as http:
            client = WaniKaniClient(http, token)
            user = client.get_user()
            if account_id is not None and account_id != user.data.id:
                raise SyncError("wanikani_account_mismatch")
            return WaniKaniData(
                user=user,
                subjects=client.get_subjects(since.get("subjects")),
                assignments=client.get_assignments(since.get("assignments")),
                review_statistics=client.get_review_statistics(since.get("review_statistics")),
            )

    def _validate_subject_links(self, data: WaniKaniData) -> None:
        with self._cache.session() as session:
            subject_ids = set(session.scalars(select(Subject.id)))
        subject_ids.update(subject.id for subject in data.subjects)
        for progress in chain(data.assignments, data.review_statistics):
            if progress.data.subject_id not in subject_ids:
                raise SyncError("wanikani_invalid_response")

    def _save(self, data: WaniKaniData, kind: SyncKind, started_at: datetime) -> SyncStatus:
        full = kind == "full"
        counts = CollectionCounts(
            subjects=len(data.subjects),
            assignments=len(data.assignments),
            review_statistics=len(data.review_statistics),
        )
        with self._cache.session() as session, session.begin():
            user = self._save_user(session, data.user)
            save_collection(session, Subject.__table__, "id", [
                {
                    **row.data.model_dump(mode="python"),
                    "id": row.id,
                    "subject_type": row.object,
                    "updated_at": row.data_updated_at,
                    "active": True,
                }
                for row in data.subjects
            ], full=full)
            save_collection(session, Assignment.__table__, "subject_id", [
                {
                    **row.data.model_dump(),
                    "id": row.id,
                    "updated_at": row.data_updated_at,
                    "active": True,
                }
                for row in data.assignments
            ], full=full)
            save_collection(session, ReviewStatistic.__table__, "subject_id", [
                {
                    **row.data.model_dump(),
                    "id": row.id,
                    "updated_at": row.data_updated_at,
                    "active": True,
                }
                for row in data.review_statistics
            ], full=full)

            run = SyncRun(
                kind=kind,
                outcome="succeeded",
                started_at=started_at,
                finished_at=self._now(),
                counts=counts.model_dump(),
            )
            session.add(run)
            session.flush()
            for name in COLLECTIONS:
                cursor = session.get(SyncCursor, name)
                if cursor is None:
                    session.add(SyncCursor(collection=name, updated_after=started_at, sync_run_id=run.id))
                else:
                    cursor.updated_after = max(cursor.updated_after, started_at)
                    cursor.sync_run_id = run.id

        return SyncStatus(
            source=self._settings.wanikani_mode,
            state="idle",
            last_success_at=run.finished_at,
            latest_run=SyncRunSummary.from_run(run),
            user=UserSummary(username=user.username, level=user.level),
        )

    @staticmethod
    def _save_user(session: Session, user: UserResource) -> CachedUser:
        account = session.get(CachedUser, 1)
        if account is None:
            account = CachedUser(id=1, upstream_id=user.data.id)
            session.add(account)
        elif account.upstream_id != user.data.id:
            raise SyncError("wanikani_account_mismatch")
        elif account.updated_at >= user.data_updated_at:
            return account

        account.username = user.data.username
        account.level = user.data.level
        subscription = user.data.subscription
        account.max_level_granted = subscription.max_level_granted if subscription is not None else None
        account.updated_at = user.data_updated_at
        return account

    def _record_failure(self, kind: SyncKind, started_at: datetime, error: SyncError) -> None:
        if error.code == "sync_cache_version_unsupported":
            return
        try:
            with self._cache.session() as session, session.begin():
                session.add(SyncRun(
                    kind=kind,
                    outcome="failed",
                    started_at=started_at,
                    finished_at=self._now(),
                    error_code=error.code,
                ))
        except (OSError, SQLAlchemyError, SyncError) as storage_error:
            logger.error("Unable to record the WaniKani sync failure (%s)", type(storage_error).__name__)
