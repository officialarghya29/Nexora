"""SQLite persistence tests."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.exceptions import PersistenceError
from app.database.repository import EditionRecord, EditionRepository
from tests.conftest import make_edition


def test_save_and_retrieve_edition(settings):
    repository = EditionRepository(settings.database_url)
    repository.init_db()
    assert repository.get_latest() is None

    edition = make_edition()
    repository.save_edition(edition, "# markdown")

    latest = repository.get_latest()
    assert latest is not None
    assert latest.edition_id == edition.edition_id
    assert latest.total_stories == edition.total_stories
    assert repository.get_markdown(edition.edition_id) == "# markdown"
    assert repository.count() == 1


def test_edition_survives_new_repository_instance(settings):
    edition = make_edition()
    repository = EditionRepository(settings.database_url)
    repository.init_db()
    repository.save_edition(edition, "# markdown")

    reopened = EditionRepository(settings.database_url)
    latest = reopened.get_latest()
    assert latest is not None
    assert latest.edition_id == edition.edition_id


def test_only_latest_edition_is_marked_published(settings):
    repository = EditionRepository(settings.database_url)
    repository.init_db()
    first = make_edition()
    second = make_edition()
    repository.save_edition(first, "# first")
    repository.save_edition(second, "# second")

    latest = repository.get_latest()
    assert latest is not None and latest.edition_id == second.edition_id
    assert repository.get_by_id(first.edition_id) is not None
    assert repository.count() == 2

    with repository._session_factory() as session:
        published = session.scalars(
            select(EditionRecord).where(EditionRecord.is_published.is_(True))
        ).all()
    assert len(published) == 1
    assert published[0].edition_id == second.edition_id


def test_corrupt_payload_raises_persistence_error(settings):
    repository = EditionRepository(settings.database_url)
    repository.init_db()
    edition = make_edition()
    repository.save_edition(edition, "# markdown")

    with repository._session_factory() as session:
        record = session.scalar(select(EditionRecord))
        assert record is not None
        record.payload_json = "{not valid json"
        session.commit()

    with pytest.raises(PersistenceError):
        repository.get_latest()
