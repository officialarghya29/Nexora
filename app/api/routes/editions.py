"""Edition publishing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.schemas.editions import (
    EditionDetailResponse,
    GenerationResponse,
    LatestEditionResponse,
)
from app.core.exceptions import NexoraError, PipelineError
from app.core.logging import get_logger
from app.database.repository import EditionRepository
from app.digest.json_builder import build_edition_json
from app.pipeline.orchestrator import NewsPipeline

logger = get_logger(__name__)
router = APIRouter(prefix="/editions", tags=["editions"])


def get_pipeline(request: Request) -> NewsPipeline:
    return request.app.state.pipeline


def get_repository(request: Request) -> EditionRepository:
    return request.app.state.repository


@router.post(
    "/generate",
    response_model=GenerationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run the full news intelligence pipeline and publish a new edition",
)
async def generate_edition(
    pipeline: NewsPipeline = Depends(get_pipeline),
) -> GenerationResponse:
    try:
        summary = await pipeline.run()
    except PipelineError as exc:
        logger.error("edition_generation_failed", extra={"error": str(exc)})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=exc.to_dict(),
        ) from exc
    except NexoraError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=exc.to_dict(),
        ) from exc

    return GenerationResponse(
        edition_id=summary.edition_id,
        status=summary.status,  # type: ignore[arg-type]
        generated_at=summary.generated_at,
        items_fetched=summary.items_fetched,
        items_parsed=summary.items_parsed,
        duplicates_merged=summary.duplicates_merged,
        total_clusters=summary.total_clusters,
        stories_extracted=summary.stories_extracted,
        stories_published=summary.stories_published,
        stories_requiring_review=summary.stories_requiring_review,
        duration_seconds=round(summary.duration_seconds, 3),
        statistics=summary.statistics,
        markdown_path=summary.markdown_path,
        json_path=summary.json_path,
        warnings=summary.warnings,
    )


@router.get(
    "/latest",
    response_model=LatestEditionResponse,
    summary="Retrieve the most recently published edition",
)
async def latest_edition(
    repository: EditionRepository = Depends(get_repository),
) -> LatestEditionResponse:
    edition = repository.get_latest()
    if edition is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "NotFound", "message": "No edition has been published yet."},
        )
    payload = build_edition_json(edition)
    markdown = repository.get_markdown(edition.edition_id) or ""
    return LatestEditionResponse.model_validate({**payload, "markdown": markdown})
