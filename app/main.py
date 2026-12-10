"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.routes import editions
from app.api.schemas.editions import HealthResponse
from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.database.repository import EditionRepository
from app.ingestion.base import SourceConfig
from app.intelligence.llm_provider import LLMProvider
from app.pipeline.orchestrator import NewsPipeline


def create_app(
    settings: Settings | None = None,
    *,
    provider: LLMProvider | None = None,
    sources: list[SourceConfig] | None = None,
) -> FastAPI:
    app_settings = settings or get_settings()
    setup_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        repository = EditionRepository(app_settings.database_url)
        repository.init_db()
        pipeline = NewsPipeline(
            app_settings,
            provider=provider,
            repository=repository,
            sources=sources,
        )
        app.state.settings = app_settings
        app.state.repository = repository
        app.state.pipeline = pipeline
        yield
        await pipeline.aclose()

    application = FastAPI(
        title="Nexora — News Intelligence & Digest API",
        description=(
            "Automated multi-source news ingestion, deduplication, LLM structured "
            "extraction, fact grounding, ranking and digest publishing."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    application.include_router(editions.router)

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health(request: Request) -> HealthResponse:
        repository: EditionRepository = request.app.state.repository
        return HealthResponse(
            status="ok",
            app=app_settings.app_name,
            editions_stored=repository.count(),
        )

    @application.get("/", tags=["system"])
    def index() -> dict:
        return {
            "app": app_settings.app_name,
            "docs": "/docs",
            "generate": "POST /editions/generate",
            "latest": "GET /editions/latest",
        }

    return application


app = create_app()
