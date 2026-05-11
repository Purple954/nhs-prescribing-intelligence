"""NHS Prescribing Intelligence Platform — pipeline orchestrator.

Runs the full ingestion → dbt pipeline, or either stage in isolation.

Usage
-----
    python setup.py                    # ingest + dbt (full run)
    python setup.py --ingest-only      # ingest only, skip dbt
    python setup.py --dbt-only         # dbt only, data must already exist
    python setup.py --months-back 6    # ingest last N months then dbt

Exit codes: 0 = success, 1 = partial failure (some months skipped),
            2 = complete failure.
"""

import argparse
import logging
import subprocess
import sys
from datetime import date

from ingestion.config import generate_month_range, get_settings
from ingestion.extractor import NHSBSAPrescribingExtractor
from ingestion.loader import DuckDBLoader
from ingestion.validator import PrescribingDataValidator, ValidationError

logger = logging.getLogger(__name__)


# ── CLI ───────────────────────────────────────────────────────────────────────


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setup.py",
        description="NHS Prescribing Intelligence Platform pipeline orchestrator",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--ingest-only",
        action="store_true",
        help="Run ingestion only; skip dbt",
    )
    mode.add_argument(
        "--dbt-only",
        action="store_true",
        help="Run dbt only; data must already be in DuckDB",
    )
    parser.add_argument(
        "--months-back",
        type=int,
        metavar="N",
        help="Ingest the last N complete months from today instead of the configured date window",
    )
    return parser.parse_args()


# ── Month range helpers ───────────────────────────────────────────────────────


def _months_back_range(n: int) -> list[str]:
    """Return the last N complete months ending before today."""
    today = date.today()
    end_year, end_month = today.year, today.month - 1
    if end_month == 0:
        end_month = 12
        end_year -= 1

    start_month = end_month - n + 1
    start_year = end_year
    while start_month <= 0:
        start_month += 12
        start_year -= 1

    start = f"{start_year:04d}-{start_month:02d}"
    end = f"{end_year:04d}-{end_month:02d}"
    return generate_month_range(start, end)


# ── Ingestion stage ───────────────────────────────────────────────────────────


def run_ingestion(settings, year_months: list[str]) -> tuple[int, int]:
    """Download, validate, and load the requested months.

    Returns:
        Tuple of (months_loaded, months_failed).
    """
    extractor = NHSBSAPrescribingExtractor(settings)
    loaded = 0
    failed = 0

    with DuckDBLoader(settings) as loader:
        already_loaded = set(loader.loaded_months())

        for ym in year_months:
            if ym in already_loaded:
                logger.info("Month %s already in bronze — skipping download", ym)
                loaded += 1
                continue

            try:
                logger.info("--- Processing month: %s ---", ym)
                df = extractor.extract_month(ym)

                validator = PrescribingDataValidator(year_month=ym)
                validator.validate(df)

                rows = loader.load_month(df, ym)
                logger.info("Month %s: inserted %d rows", ym, rows)
                loaded += 1

            except ValidationError as exc:
                logger.error("Validation failed for %s: %s", ym, exc)
                failed += 1
            except Exception as exc:
                logger.error("Failed to process %s: %s", ym, exc)
                failed += 1

        logger.info(
            "Ingestion complete. Total rows in bronze: %d",
            loader.row_count(),
        )

    return loaded, failed


# ── dbt stage ────────────────────────────────────────────────────────────────


def run_dbt(settings) -> bool:
    """Run dbt deps → dbt run → dbt test.

    Returns:
        True if all dbt commands succeeded.
    """
    project_dir = settings.dbt_project_dir
    profiles_dir = settings.dbt_profiles_dir

    base_cmd = [
        "dbt",
        "--project-dir", project_dir,
        "--profiles-dir", profiles_dir,
    ]

    steps = [
        ("dbt deps", base_cmd + ["deps"]),
        ("dbt run", base_cmd + ["run"]),
        ("dbt test", base_cmd + ["test"]),
    ]

    for label, cmd in steps:
        logger.info("Running: %s", label)
        result = subprocess.run(cmd, capture_output=False)
        if result.returncode != 0:
            logger.error("%s failed with exit code %d", label, result.returncode)
            return False
        logger.info("%s completed successfully", label)

    return True


# ── Entry point ───────────────────────────────────────────────────────────────


def main() -> int:
    args = _parse_args()
    settings = get_settings()

    logger.info("=== NHS Prescribing Intelligence Platform ===")
    logger.info(
        "Mode: %s",
        "dbt-only" if args.dbt_only else
        "ingest-only" if args.ingest_only else
        "full pipeline",
    )

    exit_code = 0

    # ── Ingestion ─────────────────────────────────────────────────────────────
    if not args.dbt_only:
        if args.months_back:
            year_months = _months_back_range(args.months_back)
            logger.info("Date window: last %d months → %s to %s", args.months_back, year_months[0], year_months[-1])
        else:
            year_months = generate_month_range(
                settings.ingest_start_month,
                settings.ingest_end_month,
            )
            logger.info(
                "Date window: %s to %s (%d months)",
                settings.ingest_start_month,
                settings.ingest_end_month,
                len(year_months),
            )

        loaded, failed = run_ingestion(settings, year_months)

        logger.info(
            "Ingestion summary: loaded=%d failed=%d total=%d",
            loaded, failed, len(year_months),
        )

        if failed > 0 and loaded == 0:
            logger.error("No months successfully loaded. Aborting.")
            return 2

        if failed > 0:
            logger.warning("%d month(s) failed — pipeline continues with partial data", failed)
            exit_code = 1

    # ── dbt ──────────────────────────────────────────────────────────────────
    if not args.ingest_only:
        success = run_dbt(settings)
        if not success:
            logger.error("dbt stage failed")
            return 2

    logger.info("=== Pipeline complete (exit code %d) ===", exit_code)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
