"""Configuration loading, including the shipped .env.example quickstart file."""

from __future__ import annotations

import shutil
from pathlib import Path

from app.core.config import BASE_DIR, Settings


def test_blank_optional_values_are_treated_as_unset(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_API_KEY=\nLLM_INPUT_PRICE_PER_1K=\nLLM_OUTPUT_PRICE_PER_1K=\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.llm_api_key is None
    assert settings.llm_input_price_per_1k is None
    assert settings.llm_output_price_per_1k is None


def test_whitespace_optional_values_are_treated_as_unset(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_INPUT_PRICE_PER_1K=   \nLLM_OUTPUT_PRICE_PER_1K=   \n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.llm_input_price_per_1k is None
    assert settings.llm_output_price_per_1k is None


def test_shipped_env_example_loads(tmp_path: Path) -> None:
    """The README tells users to copy .env.example; it must not break startup."""
    env_file = tmp_path / ".env"
    shutil.copyfile(BASE_DIR / ".env.example", env_file)

    settings = Settings(_env_file=env_file)

    assert settings.app_name == "Nexora"
    assert settings.llm_provider == "mock"
    assert settings.llm_input_price_per_1k is None
    assert settings.llm_output_price_per_1k is None
