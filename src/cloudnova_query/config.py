"""Settings read from environment variables.

API credentials are not handled here: the Anthropic SDK reads them itself.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_FILE = Path("data/cloudnova_invoices.csv")
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_LOG_FILE = Path("logs/requests.jsonl")


@dataclass(frozen=True)
class Settings:
    data_file: Path
    model: str
    log_file: Path


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Return the settings, using the default for anything unset or blank."""
    data_file = env.get("CLOUDNOVA_DATA_FILE", "").strip()
    model = env.get("CLOUDNOVA_MODEL", "").strip()
    log_file = env.get("CLOUDNOVA_LOG_FILE", "").strip()
    return Settings(
        data_file=Path(data_file) if data_file else DEFAULT_DATA_FILE,
        model=model or DEFAULT_MODEL,
        log_file=Path(log_file) if log_file else DEFAULT_LOG_FILE,
    )
