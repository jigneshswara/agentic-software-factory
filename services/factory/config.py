"""Runtime configuration, read from environment variables with safe defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

# Bedrock inference profile IDs for the current Claude family. Override per role with
# ASF_MODEL_<ROLE> (for example ASF_MODEL_ARCHITECT=global.anthropic.claude-opus-5-5).
OPUS = "global.anthropic.claude-opus-5-5"
SONNET = "global.anthropic.claude-sonnet-5-5"
HAIKU = "global.anthropic.claude-haiku-5-5"

DEFAULT_MODELS: dict[str, str] = {
    "requirements": SONNET,
    "architect": OPUS,
    "developer": SONNET,
    "reviewer": OPUS,
    "fixer": SONNET,
}


def model_for(role: str) -> str:
    return os.environ.get(f"ASF_MODEL_{role.upper()}", DEFAULT_MODELS.get(role, SONNET))


@dataclass(frozen=True)
class Settings:
    region: str = field(default_factory=lambda: os.environ.get("AWS_REGION", "us-east-1"))
    runs_table: str = field(default_factory=lambda: os.environ.get("RUNS_TABLE", ""))
    artifacts_bucket: str = field(default_factory=lambda: os.environ.get("ARTIFACTS_BUCKET", ""))
    templates_dir: str = field(
        default_factory=lambda: os.environ.get(
            "ASF_TEMPLATES_DIR",
            os.path.join(os.path.dirname(__file__), "..", "..", "templates"),
        )
    )


def settings() -> Settings:
    return Settings()
