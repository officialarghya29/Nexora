"""SQLite persistence for published editions."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import BASE_DIR
from app.core.exceptions import PersistenceError
from app.core.logging import get_logger
from app.models.edition import Edition

logger = get_logger(__name__)


class Base(DeclarativeBase):
    pass


class EditionRecord(Base):
    __tablename__ = "editions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    edition_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    publication_date: Mapped[date] = mapped_column(Date, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    statistics_json: Mapped[str] = mapped_column(Text, nullable=False)
    markdown: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="published", nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )


def _sqlite_url(database_url: str) -> tuple[str, dict]:
    connect_args: dict = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        prefix = "sqlite:///"
        if database_url.startswith(prefix):
            path = Path(database_url[len(prefix):])
            if str(path) != ":memory:":
                path.parent.mkdir(parents=True, exist_ok=True)
    return database_url, connect_args


class EditionRepository:
    """Reusable repository layer; only completed editions become latest."""

    def __init__(self, database_url: str | None = None) -> None:
        url = database_url or f"sqlite:///{BASE_DIR / 'nexora.db'}"
        url, connect_args = _sqlite_url(url)
        self.engine = create_engine(url, connect_args=connect_args, future=True)
        self._session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def init_db(self) -> None:
        Base.metadata.create_all(self.engine)

    def save_edition(self, edition: Edition, markdown: str) -> None:
        payload_json = edition.model_dump_json()
        statistics_json = json.dumps(
            edition.generation_statistics.model_dump(mode="json"), ensure_ascii=False
        )
        try:
            with self._session_factory() as session:
                session.execute(
                    select(EditionRecord).where(EditionRecord.is_published.is_(True))
                )
                # Demote previous editions and publish this one atomically.
                for record in session.scalars(
                    select(EditionRecord).where(EditionRecord.is_published.is_(True))
                ):
                    record.is_published = False

                existing = session.scalar(
                    select(EditionRecord).where(EditionRecord.edition_id == edition.edition_id)
                )
                if existing is not None:
                    existing.payload_json = payload_json
                    existing.statistics_json = statistics_json
                    existing.markdown = markdown
                    existing.is_published = True
                    existing.status = "published"
                else:
                    session.add(
                        EditionRecord(
                            edition_id=edition.edition_id,
                            title=edition.title,
                            generated_at=edition.generated_at,
                            publication_date=edition.publication_date,
                            payload_json=payload_json,
                            statistics_json=statistics_json,
                            markdown=markdown,
                            status="published",
                            is_published=True,
                        )
                    )
                session.commit()
        except Exception as exc:  # noqa: BLE001
            logger.error("edition_persistence_failed", extra={"error": str(exc)})
            raise PersistenceError(f"failed to persist edition: {exc}") from exc

    def get_latest(self) -> Edition | None:
        with self._session_factory() as session:
            record = session.scalar(
                select(EditionRecord)
                .where(EditionRecord.is_published.is_(True))
                .order_by(EditionRecord.generated_at.desc())
            )
            return self._to_edition(record) if record else None

    def get_by_id(self, edition_id: str) -> Edition | None:
        with self._session_factory() as session:
            record = session.scalar(
                select(EditionRecord).where(EditionRecord.edition_id == edition_id)
            )
            return self._to_edition(record) if record else None

    def get_markdown(self, edition_id: str) -> str | None:
        with self._session_factory() as session:
            record = session.scalar(
                select(EditionRecord).where(EditionRecord.edition_id == edition_id)
            )
            return record.markdown if record else None

    def count(self) -> int:
        with self._session_factory() as session:
            return len(session.scalars(select(EditionRecord.id)).all())

    @staticmethod
    def _to_edition(record: EditionRecord) -> Edition:
        try:
            return Edition.model_validate_json(record.payload_json)
        except Exception as exc:  # noqa: BLE001
            raise PersistenceError(f"stored edition is corrupt: {exc}") from exc
