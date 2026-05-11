"""Configuration management for the NHS Prescribing Intelligence ingestion pipeline.

All settings are loaded from environment variables or a .env file.
No values are hardcoded. Copy .env.example to .env and edit before running.
"""

import logging
from pathlib import Path
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def configure_logging(level: str, log_file: Optional[str] = None) -> None:
    """Configure structured logging with optional file output.

    Args:
        level: Log level string (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        log_file: Optional path to a log file. Logs to stdout if None.
    """
    handlers: list[logging.Handler] = [logging.StreamHandler()]

    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file))

    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
        handlers=handlers,
        force=True,
    )


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file.

    Precedence: environment variables > .env file > field defaults.
    All fields map directly to the environment variable names in .env.example.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── DuckDB ────────────────────────────────────────────────────────────────
    duckdb_path: str = "./data/nhs_prescribing.duckdb"

    # ── Schema names ─────────────────────────────────────────────────────────
    bronze_schema: str = "bronze"
    silver_schema: str = "silver"
    gold_schema: str = "gold"

    # ── Ingestion date window ─────────────────────────────────────────────────
    ingest_start_month: str = "2023-01"
    ingest_end_month: str = "2024-12"

    # ── NHSBSA open data ─────────────────────────────────────────────────────
    nhsbsa_base_url: str = "https://opendata.nhsbsa.net"
    nhsbsa_dataset_id: str = "prescription-cost-analysis-pca-monthly-data"
    http_timeout: int = 60
    http_max_retries: int = 3
    http_backoff_factor: float = 2.0

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = "INFO"
    log_file: Optional[str] = None

    # ── dbt ───────────────────────────────────────────────────────────────────
    dbt_project_dir: str = "./dbt_project"
    dbt_profiles_dir: str = "./dbt_project"

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Ensure log_level is a valid Python logging level."""
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in valid:
            raise ValueError(f"log_level must be one of {valid}, got '{v}'")
        return upper

    @field_validator("ingest_start_month", "ingest_end_month")
    @classmethod
    def validate_month_format(cls, v: str) -> str:
        """Ensure month strings are in YYYY-MM format."""
        parts = v.split("-")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            raise ValueError(f"Month must be in YYYY-MM format, got '{v}'")
        year, month = int(parts[0]), int(parts[1])
        if not (2000 <= year <= 2099):
            raise ValueError(f"Year must be between 2000 and 2099, got {year}")
        if not (1 <= month <= 12):
            raise ValueError(f"Month must be between 1 and 12, got {month}")
        return v


def get_settings() -> Settings:
    """Instantiate Settings and configure logging.

    Returns:
        A fully initialised Settings instance.
    """
    settings = Settings()
    configure_logging(settings.log_level, settings.log_file)
    return settings


def generate_month_range(start: str, end: str) -> list[str]:
    """Generate an inclusive list of YYYY-MM strings between start and end.

    Args:
        start: Start month in YYYY-MM format.
        end: End month in YYYY-MM format.

    Returns:
        List of YYYY-MM strings, e.g. ['2023-01', '2023-02', ...].

    Raises:
        ValueError: If start is after end, or if formats are invalid.
    """
    start_year, start_month = map(int, start.split("-"))
    end_year, end_month = map(int, end.split("-"))

    if (start_year, start_month) > (end_year, end_month):
        raise ValueError(f"start_month {start} is after end_month {end}")

    months: list[str] = []
    y, m = start_year, start_month
    while (y, m) <= (end_year, end_month):
        months.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            m = 1
            y += 1

    return months
