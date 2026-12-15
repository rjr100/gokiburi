import sqlite3
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path
from threading import Lock

from sqlalchemy import JSON, DateTime, Dialect, ForeignKey, Table, URL, create_engine, event, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.types import TypeDecorator

from gokiburi.sync_errors import SyncError

SCHEMA_VERSION = 1


class UtcDateTime(TypeDecorator[datetime]):
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.astimezone(UTC).replace(tzinfo=None) if value is not None else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None else None


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UtcDateTime()}


class CachedUser(Base):
    __tablename__ = "wanikani_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    upstream_id: Mapped[str] = mapped_column(unique=True)
    username: Mapped[str]
    level: Mapped[int]
    max_level_granted: Mapped[int | None]
    updated_at: Mapped[datetime]


class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    subject_type: Mapped[str]
    characters: Mapped[str | None]
    level: Mapped[int]
    hidden_at: Mapped[datetime | None]
    meanings: Mapped[list[dict]] = mapped_column(JSON)
    readings: Mapped[list[dict]] = mapped_column(JSON)
    parts_of_speech: Mapped[list[str]] = mapped_column(JSON)
    active: Mapped[bool]
    updated_at: Mapped[datetime]


class Assignment(Base):
    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"), unique=True)
    subject_type: Mapped[str]
    srs_stage: Mapped[int]
    hidden: Mapped[bool]
    unlocked_at: Mapped[datetime | None]
    started_at: Mapped[datetime | None]
    passed_at: Mapped[datetime | None]
    available_at: Mapped[datetime | None]
    burned_at: Mapped[datetime | None]
    resurrected_at: Mapped[datetime | None]
    active: Mapped[bool]
    updated_at: Mapped[datetime]


class ReviewStatistic(Base):
    __tablename__ = "review_statistics"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"), unique=True)
    subject_type: Mapped[str]
    hidden: Mapped[bool]
    meaning_correct: Mapped[int]
    meaning_incorrect: Mapped[int]
    reading_correct: Mapped[int]
    reading_incorrect: Mapped[int]
    active: Mapped[bool]
    updated_at: Mapped[datetime]


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    outcome: Mapped[str]
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime]
    counts: Mapped[dict[str, int] | None] = mapped_column(JSON(none_as_null=True))
    error_code: Mapped[str | None]


class SyncCursor(Base):
    __tablename__ = "sync_cursors"

    collection: Mapped[str] = mapped_column(primary_key=True)
    updated_after: Mapped[datetime]
    sync_run_id: Mapped[int] = mapped_column(ForeignKey("sync_runs.id"))


def enable_foreign_keys(connection: sqlite3.Connection, _record: object) -> None:
    previous_autocommit = connection.autocommit
    connection.autocommit = True
    try:
        connection.execute("PRAGMA foreign_keys = ON").close()
    finally:
        connection.autocommit = previous_autocommit


class SyncCache:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.engine = create_engine(
            URL.create("sqlite+pysqlite", database=str(self.path)),
            connect_args={"autocommit": False},
        )
        event.listen(self.engine, "connect", enable_foreign_keys)
        self._schema_lock = Lock()
        self._initialized = False

    def session(self) -> Session:
        with self._schema_lock:
            if not self._initialized:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.engine.begin() as connection:
                    version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
                    if version == 0:
                        Base.metadata.create_all(connection)
                        connection.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")
                    elif version != SCHEMA_VERSION:
                        raise SyncError("sync_cache_version_unsupported")
                self._initialized = True
        return Session(self.engine, expire_on_commit=False)


def save_collection(
    session: Session, table: Table, key: str, rows: list[dict], *, full: bool
) -> None:
    key_column = table.c[key]
    if rows:
        statement = insert(table)
        incoming = statement.excluded
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[key_column],
                set_={name: incoming[name] for name in rows[0] if name != key},
                where=(incoming.updated_at > table.c.updated_at)
                | ((incoming.updated_at == table.c.updated_at) & table.c.active.is_(False)),
            ),
            rows,
        )

    if full:
        received_keys = {row[key] for row in rows}
        active_keys = set(session.scalars(select(key_column).where(table.c.active)))
        for missing in batched(active_keys - received_keys, 500):
            session.execute(update(table).where(key_column.in_(missing)).values(active=False))

