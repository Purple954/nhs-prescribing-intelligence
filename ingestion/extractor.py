"""NHS BSA Prescribing data extractor.

Downloads monthly prescription cost analysis CSV files from the NHS Business
Services Authority open data portal (CKAN). Implements CKAN API resource
discovery so the correct download URL is resolved for each requested month,
rather than depending on a hardcoded URL pattern that could break on
NHSBSA infrastructure changes.

Retry logic uses exponential backoff and is applied to all HTTP requests.
Server errors (5xx) and connection failures trigger retries. Client errors
(4xx) are raised immediately without retrying.
"""

import io
import logging
import time
from typing import Optional

import pandas as pd
import requests

from ingestion.config import Settings

logger = logging.getLogger(__name__)

# CKAN API path on the NHSBSA open data portal
_CKAN_PACKAGE_SHOW = "/api/3/action/package_show"


class NHSBSAPrescribingExtractor:
    """Downloads NHS BSA Prescription Cost Analysis monthly CSV files.

    Uses the NHSBSA CKAN API to discover the download URL for each
    requested month, then downloads and parses the CSV.

    Args:
        settings: Application settings instance.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "nhs-prescribing-intelligence/1.0"})
        self._resource_cache: Optional[list[dict]] = None

    # ── CKAN resource discovery ───────────────────────────────────────────────

    def _get_package_resources(self) -> list[dict]:
        """Fetch the list of dataset resources from the CKAN API.

        Results are cached for the lifetime of the extractor instance to
        avoid repeated API calls when downloading multiple months.

        Returns:
            List of resource dicts from the CKAN package response.

        Raises:
            RuntimeError: If the CKAN API returns a failure response.
        """
        if self._resource_cache is not None:
            return self._resource_cache

        url = f"{self._settings.nhsbsa_base_url}{_CKAN_PACKAGE_SHOW}"
        params = {"id": self._settings.nhsbsa_dataset_id}

        logger.info("Fetching CKAN package resources: dataset=%s", self._settings.nhsbsa_dataset_id)
        response = self._make_request(url, params=params)

        payload = response.json()
        if not payload.get("success"):
            error = payload.get("error", {})
            raise RuntimeError(
                f"CKAN API returned success=false for dataset "
                f"'{self._settings.nhsbsa_dataset_id}': {error}"
            )

        resources: list[dict] = payload["result"]["resources"]
        logger.info("CKAN API returned %d resources", len(resources))
        self._resource_cache = resources
        return resources

    def _find_resource_url(self, year_month: str) -> str:
        """Resolve the CSV download URL for a given year-month.

        Searches CKAN resource names and URLs for the YYYYMM string
        (e.g. '202301') to find the matching monthly file.

        Args:
            year_month: Month string in YYYY-MM format, e.g. '2023-01'.

        Returns:
            Direct download URL for the CSV file.

        Raises:
            ValueError: If no CSV resource matching the month is found.
        """
        year, month = year_month.split("-")
        yyyymm = f"{year}{month}"

        resources = self._get_package_resources()

        for resource in resources:
            fmt = resource.get("format", "").upper()
            if fmt != "CSV":
                continue

            name = resource.get("name", "").upper().replace(" ", "").replace("_", "")
            url = resource.get("url", "").upper()

            if yyyymm in name or yyyymm in url:
                download_url: str = resource["url"]
                logger.debug(
                    "Resolved resource for %s: name=%r url=%s",
                    year_month,
                    resource.get("name"),
                    download_url,
                )
                return download_url

        raise ValueError(
            f"No CSV resource found for month {year_month} in NHSBSA dataset "
            f"'{self._settings.nhsbsa_dataset_id}'. "
            "The dataset may not yet have been published for this period, "
            "or the resource naming convention may have changed."
        )

    # ── HTTP ──────────────────────────────────────────────────────────────────

    def _make_request(
        self,
        url: str,
        params: Optional[dict] = None,
    ) -> requests.Response:
        """Make an HTTP GET request with exponential backoff retry logic.

        Retries on server errors (5xx) and connection/timeout failures.
        Does not retry on client errors (4xx).

        Args:
            url: URL to request.
            params: Optional query parameters.

        Returns:
            Successful requests.Response object.

        Raises:
            requests.HTTPError: On non-retryable client errors.
            RuntimeError: After exhausting all retry attempts.
        """
        max_retries = self._settings.http_max_retries
        backoff = self._settings.http_backoff_factor
        last_exc: Optional[Exception] = None

        for attempt in range(1, max_retries + 1):
            try:
                logger.info(
                    "GET %s (attempt %d/%d)",
                    url.split("?")[0],
                    attempt,
                    max_retries,
                )
                response = self._session.get(
                    url,
                    params=params,
                    timeout=self._settings.http_timeout,
                )
                response.raise_for_status()
                logger.info("GET succeeded: status=%d bytes=%d", response.status_code, len(response.content))
                return response

            except requests.exceptions.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else "unknown"
                logger.warning(
                    "HTTP error on attempt %d/%d: status=%s url=%s",
                    attempt, max_retries, status, url,
                )
                # Client errors (4xx) are not retried
                if exc.response is not None and exc.response.status_code < 500:
                    raise
                last_exc = exc

            except requests.exceptions.ConnectionError as exc:
                logger.warning(
                    "Connection error on attempt %d/%d: %s url=%s",
                    attempt, max_retries, exc, url,
                )
                last_exc = exc

            except requests.exceptions.Timeout:
                logger.warning(
                    "Timeout on attempt %d/%d after %ds: url=%s",
                    attempt, max_retries, self._settings.http_timeout, url,
                )
                last_exc = TimeoutError(f"Request timed out after {self._settings.http_timeout}s")

            if attempt < max_retries:
                sleep_for = backoff ** (attempt - 1)
                logger.info("Retrying in %.1fs...", sleep_for)
                time.sleep(sleep_for)

        raise RuntimeError(
            f"Failed to GET {url} after {max_retries} attempt(s)"
        ) from last_exc

    # ── Public interface ──────────────────────────────────────────────────────

    def extract_month(self, year_month: str) -> pd.DataFrame:
        """Download and parse the prescribing data for a single month.

        Args:
            year_month: Month string in YYYY-MM format, e.g. '2023-01'.

        Returns:
            DataFrame with all columns from the source CSV plus a
            '_source_month' column (YYYY-MM string).

        Raises:
            ValueError: If no resource is found for the requested month.
            RuntimeError: If the download fails after all retries.
        """
        logger.info("Extracting month: %s", year_month)

        resource_url = self._find_resource_url(year_month)
        response = self._make_request(resource_url)

        df = pd.read_csv(
            io.StringIO(response.text),
            dtype=str,
            keep_default_na=False,
            low_memory=False,
        )

        df["_source_month"] = year_month

        logger.info(
            "Extracted month=%s rows=%d columns=%d",
            year_month, len(df), len(df.columns),
        )
        return df

    def extract(self, year_months: list[str]) -> pd.DataFrame:
        """Download and concatenate prescribing data for multiple months.

        Months that fail to download are logged as errors and skipped.
        If no months succeed, a RuntimeError is raised.

        Args:
            year_months: List of month strings in YYYY-MM format.

        Returns:
            Concatenated DataFrame covering all successfully downloaded months.

        Raises:
            ValueError: If year_months is empty.
            RuntimeError: If all months fail to download.
        """
        if not year_months:
            raise ValueError("year_months must not be empty")

        frames: list[pd.DataFrame] = []
        failed: list[str] = []

        for ym in year_months:
            try:
                frames.append(self.extract_month(ym))
            except Exception as exc:
                logger.error("Failed to extract %s: %s", ym, exc)
                failed.append(ym)

        if failed:
            logger.warning(
                "%d month(s) failed and were skipped: %s",
                len(failed), failed,
            )

        if not frames:
            raise RuntimeError(
                f"No data extracted for any requested months: {year_months}"
            )

        combined = pd.concat(frames, ignore_index=True)
        logger.info(
            "Extraction complete: months_requested=%d months_loaded=%d total_rows=%d",
            len(year_months), len(frames), len(combined),
        )
        return combined
