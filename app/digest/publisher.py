"""Validates and writes edition.md / edition.json to disk."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.core.exceptions import ProcessingError
from app.digest.json_builder import build_edition_json
from app.digest.markdown_builder import build_edition_markdown
from app.models.edition import Edition


@dataclass
class PublicationArtifacts:
    markdown: str
    payload: dict
    markdown_path: Path
    json_path: Path


class DigestPublisher:
    def __init__(self, output_dir: Path | str) -> None:
        self.output_dir = Path(output_dir)

    def prepare(self, edition: Edition) -> PublicationArtifacts:
        """Render and validate outputs without writing anything to disk."""
        markdown = build_edition_markdown(edition)
        payload = build_edition_json(edition)

        story_ids_md = [story.story_id for story in edition.stories]
        story_ids_json = [
            story["story_id"]
            for stories in payload["categories"].values()
            for story in stories
        ]
        if sorted(story_ids_md) != sorted(story_ids_json):
            raise ProcessingError(
                "digest outputs are inconsistent: markdown and JSON story sets differ"
            )

        try:
            edition.model_dump_json()
            json.dumps(payload, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise ProcessingError(f"edition payload is not JSON serializable: {exc}") from exc

        archive_dir = self.output_dir / "archive" / edition.edition_id
        return PublicationArtifacts(
            markdown=markdown,
            payload=payload,
            markdown_path=archive_dir / "edition.md",
            json_path=archive_dir / "edition.json",
        )

    def write_archive(self, artifacts: PublicationArtifacts) -> None:
        artifacts.markdown_path.parent.mkdir(parents=True, exist_ok=True)
        artifacts.markdown_path.write_text(artifacts.markdown, encoding="utf-8")
        artifacts.json_path.write_text(
            json.dumps(artifacts.payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def write_latest(self, artifacts: PublicationArtifacts) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "edition.md").write_text(artifacts.markdown, encoding="utf-8")
        (self.output_dir / "edition.json").write_text(
            json.dumps(artifacts.payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def publish(self, edition: Edition) -> PublicationArtifacts:
        """Write both the immutable archive and the convenience latest files."""
        artifacts = self.prepare(edition)
        self.write_archive(artifacts)
        self.write_latest(artifacts)
        return artifacts
