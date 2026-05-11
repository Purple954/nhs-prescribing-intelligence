"""NHS BSA Prescribing data loader.

Writes a validated monthly prescribing DataFrame into the DuckDB bronze
layer. Loading is idempotent: if data for a given month already exists in
the target table the load is skipped, so the pipeline can be re-run safely
without duplicating rows.
"""

import logging
from pathlib import Path

import duckdb
import pandas as pd

from ingestion.config import Settings

logger = logging.getLogger(__name__)

# Bronze table that receives raw monthly prescribing data
_BRONZE_TABLE = "bronze_prescribing_raw"


class DuckDBLoader:
    """Loads validated prescribing DataFrames into the DuckDB bronze schema.

    The loader manages its own DuckDB connection for the duration of a
    pipeline run. Call :meth:`close` (or use as a context manager) when done.

    Args:
        settings: Application settings instance.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        db_path = Path(settings.duckdb_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info("Opening DuckDB: %s", db_path.resolve())
        self._conn = duckdb.connect(str(db_path))
        self._ensure_schema()
        self._ensure_table()

    # ── Context manager ───────────────────────────────────────────────────────

    def __enter__(self) -> "DuckDBLoader":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the DuckDB connection."""
        self._conn.close()
        logger.info("DuckDB connection closed")

    # ── Schema and table setup ────────────────────────────────────────────────

    def _ensure_schema(self) -> None:
        schema = self._settings.bronze_schema
        self._conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        logger.debug("Schema ready: %s", schema)

    def _ensure_table(self) -> None:
        schema = self._settings.bronze_schema
        table = _BRONZE_TABLE
        fqn = f"{schema}.{table}"

        self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {fqn} (
                ICB_CODE                    VARCHAR,
                ICB_NAME                    VARCHAR,
                BNF_CHEMICAL_SUBSTANCE      VARCHAR,
                CHEMICAL_SUBSTANCE_BNF_DESCR VARCHAR,
                BNF_CODE                    VARCHAR,
                BNF_DESCRIPTION             VARCHAR,
                BNF_CHAPTER_PLUS_CODE       VARCHAR,
                TOTAL_ITEMS                 VARCHAR,
                TOTAL_QUANTITY              VARCHAR,
                ACTUAL_COST                 VARCHAR,
                NIC                         VARCHAR,
                UNIDENTIFIED                VARCHAR,
                _source_month               VARCHAR
            )
            """
        )
        logger.debug("Table ready: %s", fqn)

    # ── Public interface ──────────────────────────────────────────────────────

    def load_month(self, df: pd.DataFrame, year_month: str) -> int:
        """Append a monthly DataFrame to the bronze table.

        Checks whether the month is already present before inserting.
        If data for ``year_month`` exists the load is skipped and 0 is
        returned.

        Args:
            df: Validated DataFrame for the month (must include _source_month).
            year_month: Month string in YYYY-MM format used for idempotency check.

        Returns:
            Number of rows inserted (0 if month was already loaded).
        """
        schema = self._settings.bronze_schema
        fqn = f"{schema}.{_BRONZE_TABLE}"

        existing = self._conn.execute(
            f"SELECT COUNT(*) FROM {fqn} WHERE _source_month = ?",
            [year_month],
        ).fetchone()[0]

        if existing > 0:
            logger.info(
                "Skipping month=%s — %d rows already loaded",
                year_month, existing,
            )
            return 0

        self._conn.execute(
            f"INSERT INTO {fqn} SELECT * FROM df"
        )
        inserted = len(df)
        logger.info(
            "Loaded month=%s rows_inserted=%d",
            year_month, inserted,
        )
        return inserted

    def row_count(self) -> int:
        """Return total row count in the bronze table.

        Returns:
            Total rows currently in bronze_prescribing_raw.
        """
        schema = self._settings.bronze_schema
        fqn = f"{schema}.{_BRONZE_TABLE}"
        return self._conn.execute(f"SELECT COUNT(*) FROM {fqn}").fetchone()[0]

    def loaded_months(self) -> list[str]:
        """Return sorted list of months already present in the bronze table.

        Returns:
            List of YYYY-MM strings.
        """
        schema = self._settings.bronze_schema
        fqn = f"{schema}.{_BRONZE_TABLE}"
        rows = self._conn.execute(
            f"SELECT DISTINCT _source_month FROM {fqn} ORDER BY 1"
        ).fetchall()
        return [r[0] for r in rows]
