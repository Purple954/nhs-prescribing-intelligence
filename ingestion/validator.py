"""NHS BSA Prescribing data validator.

Validates the schema and content of a downloaded monthly prescribing
DataFrame before it is written to the DuckDB bronze layer.

Validation is intentionally strict at schema boundaries (required columns,
data types, value constraints) and lenient about business-level anomalies
that may legitimately appear in the source data.
"""

import logging
import re
from typing import ClassVar

import pandas as pd
from pydantic import BaseModel, field_validator

logger = logging.getLogger(__name__)

# ICB ODS code: one letter followed by two digits (e.g. QHG, QE1, QOP)
_ICB_CODE_RE = re.compile(r"^[A-Z][A-Z0-9]{2}$")

# Required source columns from the NHS BSA CSV
_REQUIRED_COLUMNS: list[str] = [
    "ICB_CODE",
    "ICB_NAME",
    "BNF_CHEMICAL_SUBSTANCE",
    "CHEMICAL_SUBSTANCE_BNF_DESCR",
    "BNF_CODE",
    "BNF_DESCRIPTION",
    "BNF_CHAPTER_PLUS_CODE",
    "TOTAL_ITEMS",
    "TOTAL_QUANTITY",
    "ACTUAL_COST",
    "NIC",
    "UNIDENTIFIED",
]


class _ValidationParams(BaseModel):
    """Internal helper: validates constructor parameters."""

    year_month: str
    icb_code_column: str = "ICB_CODE"
    items_column: str = "TOTAL_ITEMS"
    cost_column: str = "NIC"

    @field_validator("year_month")
    @classmethod
    def check_year_month_format(cls, v: str) -> str:
        parts = v.split("-")
        if len(parts) != 2 or not all(p.isdigit() for p in parts):
            raise ValueError(f"year_month must be YYYY-MM, got '{v}'")
        return v


class ValidationError(Exception):
    """Raised when a prescribing DataFrame fails validation."""


class PrescribingDataValidator:
    """Validates a monthly prescribing DataFrame before bronze loading.

    Checks:
    - All required source columns are present
    - items_column (TOTAL_ITEMS) contains only non-negative numeric values
    - cost_column (NIC) contains only non-negative numeric values
    - ICB codes match the three-character ODS format

    Args:
        year_month: The month being validated, used in error messages.
        icb_code_column: Column name for ICB ODS codes.
        items_column: Column name for items dispensed count.
        cost_column: Column name for net ingredient cost.
    """

    REQUIRED_COLUMNS: ClassVar[list[str]] = _REQUIRED_COLUMNS

    def __init__(
        self,
        year_month: str,
        icb_code_column: str = "ICB_CODE",
        items_column: str = "TOTAL_ITEMS",
        cost_column: str = "NIC",
    ) -> None:
        params = _ValidationParams(
            year_month=year_month,
            icb_code_column=icb_code_column,
            items_column=items_column,
            cost_column=cost_column,
        )
        self._year_month = params.year_month
        self._icb_code_col = params.icb_code_column
        self._items_col = params.items_column
        self._cost_col = params.cost_column

    # ── Public interface ──────────────────────────────────────────────────────

    def validate(self, df: pd.DataFrame) -> None:
        """Run all validation checks on the DataFrame.

        Args:
            df: DataFrame returned by NHSBSAPrescribingExtractor.

        Raises:
            ValidationError: On the first check that fails.
        """
        logger.info(
            "Validating month=%s rows=%d columns=%d",
            self._year_month, len(df), len(df.columns),
        )

        self._check_not_empty(df)
        self._check_required_columns(df)
        self._check_non_negative(df, self._items_col)
        self._check_non_negative(df, self._cost_col)
        self._check_icb_codes(df)

        logger.info("Validation passed: month=%s", self._year_month)

    # ── Private checks ────────────────────────────────────────────────────────

    def _check_not_empty(self, df: pd.DataFrame) -> None:
        if df.empty:
            raise ValidationError(
                f"[{self._year_month}] DataFrame is empty — no rows to load"
            )

    def _check_required_columns(self, df: pd.DataFrame) -> None:
        missing = [c for c in self.REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValidationError(
                f"[{self._year_month}] Missing required columns: {missing}. "
                f"Available columns: {sorted(df.columns.tolist())}"
            )

    def _check_non_negative(self, df: pd.DataFrame, column: str) -> None:
        if column not in df.columns:
            return  # already caught by _check_required_columns

        numeric = pd.to_numeric(df[column], errors="coerce")
        negative_count = (numeric < 0).sum()
        null_count = numeric.isna().sum()

        if null_count > 0:
            logger.warning(
                "[%s] Column '%s' has %d non-numeric values that will coerce to NULL",
                self._year_month, column, null_count,
            )

        if negative_count > 0:
            raise ValidationError(
                f"[{self._year_month}] Column '{column}' contains {negative_count} "
                f"negative value(s). Prescribing data must not have negative "
                f"item counts or costs."
            )

    def _check_icb_codes(self, df: pd.DataFrame) -> None:
        if self._icb_code_col not in df.columns:
            return  # already caught by _check_required_columns

        codes = df[self._icb_code_col].dropna().astype(str)
        invalid = codes[~codes.str.match(_ICB_CODE_RE)].unique()

        # A small number of rows carry pseudo-codes for unidentified prescribers;
        # these are flagged as warnings rather than errors.
        if len(invalid) > 0:
            logger.warning(
                "[%s] Column '%s' has %d unrecognised ICB code(s): %s",
                self._year_month,
                self._icb_code_col,
                len(invalid),
                invalid[:10].tolist(),
            )
