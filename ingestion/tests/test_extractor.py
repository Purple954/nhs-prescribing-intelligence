"""Unit tests for NHSBSAPrescribingExtractor.

All HTTP calls are intercepted using the ``responses`` library so no
real network requests are made.
"""

import json

import pandas as pd
import pytest
import responses as responses_lib

from ingestion.config import Settings
from ingestion.extractor import NHSBSAPrescribingExtractor


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def settings() -> Settings:
    return Settings(
        nhsbsa_base_url="https://test.nhsbsa.net",
        nhsbsa_dataset_id="test-dataset",
        http_timeout=5,
        http_max_retries=2,
        http_backoff_factor=0.01,  # near-zero sleep in tests
    )


@pytest.fixture()
def extractor(settings: Settings) -> NHSBSAPrescribingExtractor:
    return NHSBSAPrescribingExtractor(settings)


def _ckan_payload(resources: list[dict]) -> dict:
    """Build a minimal CKAN package_show success payload."""
    return {"success": True, "result": {"resources": resources}}


def _csv_resource(name: str, url: str) -> dict:
    return {"name": name, "url": url, "format": "CSV"}


_SAMPLE_CSV = (
    "ICB_CODE,ICB_NAME,BNF_CHEMICAL_SUBSTANCE,CHEMICAL_SUBSTANCE_BNF_DESCR,"
    "BNF_CODE,BNF_DESCRIPTION,BNF_CHAPTER_PLUS_CODE,TOTAL_ITEMS,TOTAL_QUANTITY,"
    "ACTUAL_COST,NIC,UNIDENTIFIED\n"
    "QHG,Greater Manchester ICB,0501013B0,Amoxicillin,"
    "0501013B0AAABAB,Amoxicillin 500mg capsules,05: Infections,1200,14400,"
    "5400.00,5200.00,0\n"
)


# ── Tests: _find_resource_url ────────────────────────────────────────────────

@responses_lib.activate
def test_find_resource_url_matches_by_name(extractor, settings):
    """Resolves the CSV URL when YYYYMM appears in the resource name."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"
    download_url = "https://test.nhsbsa.net/files/pca_202301.csv"

    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json=_ckan_payload([_csv_resource("PCA_202301_Data", download_url)]),
        status=200,
    )

    url = extractor._find_resource_url("2023-01")
    assert url == download_url


@responses_lib.activate
def test_find_resource_url_matches_by_url(extractor, settings):
    """Falls back to matching YYYYMM in the resource URL if name doesn't match."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"
    download_url = "https://test.nhsbsa.net/store/202306_prescribing.csv"

    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json=_ckan_payload([_csv_resource("Monthly Prescribing Data", download_url)]),
        status=200,
    )

    url = extractor._find_resource_url("2023-06")
    assert url == download_url


@responses_lib.activate
def test_find_resource_url_raises_when_not_found(extractor, settings):
    """Raises ValueError if no matching CSV resource exists for the month."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"

    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json=_ckan_payload([_csv_resource("PCA_202301_Data", "https://test.nhsbsa.net/pca_202301.csv")]),
        status=200,
    )

    with pytest.raises(ValueError, match="2023-99"):
        extractor._find_resource_url("2023-99")


@responses_lib.activate
def test_find_resource_url_skips_non_csv_resources(extractor, settings):
    """Non-CSV resources (XLS, JSON) are ignored even if name matches."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"

    resources = [
        {"name": "PCA_202302_Data", "url": "https://test.nhsbsa.net/pca_202302.xls", "format": "XLS"},
        _csv_resource("PCA_202302_CSV", "https://test.nhsbsa.net/pca_202302.csv"),
    ]

    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json=_ckan_payload(resources),
        status=200,
    )

    url = extractor._find_resource_url("2023-02")
    assert url.endswith(".csv")


# ── Tests: _make_request ─────────────────────────────────────────────────────

@responses_lib.activate
def test_make_request_raises_immediately_on_404(extractor, settings):
    """Client errors (4xx) are not retried."""
    url = "https://test.nhsbsa.net/missing.csv"
    responses_lib.add(responses_lib.GET, url, status=404)

    import requests
    with pytest.raises(requests.exceptions.HTTPError):
        extractor._make_request(url)

    # Only one attempt should have been made
    assert len(responses_lib.calls) == 1


@responses_lib.activate
def test_make_request_retries_on_500(extractor, settings):
    """Server errors (5xx) trigger retries up to max_retries."""
    url = "https://test.nhsbsa.net/data.csv"

    # First attempt fails, second succeeds
    responses_lib.add(responses_lib.GET, url, status=500)
    responses_lib.add(responses_lib.GET, url, body=_SAMPLE_CSV.encode(), status=200)

    response = extractor._make_request(url)
    assert response.status_code == 200
    assert len(responses_lib.calls) == 2


@responses_lib.activate
def test_make_request_raises_after_max_retries(extractor, settings):
    """RuntimeError is raised when all retry attempts are exhausted."""
    url = "https://test.nhsbsa.net/broken.csv"

    for _ in range(settings.http_max_retries):
        responses_lib.add(responses_lib.GET, url, status=503)

    with pytest.raises(RuntimeError, match="Failed to GET"):
        extractor._make_request(url)

    assert len(responses_lib.calls) == settings.http_max_retries


# ── Tests: extract_month ─────────────────────────────────────────────────────

@responses_lib.activate
def test_extract_month_returns_dataframe_with_source_month(extractor, settings):
    """extract_month adds _source_month column and returns a DataFrame."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"
    download_url = "https://test.nhsbsa.net/pca_202304.csv"

    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json=_ckan_payload([_csv_resource("PCA_202304", download_url)]),
        status=200,
    )
    responses_lib.add(
        responses_lib.GET,
        download_url,
        body=_SAMPLE_CSV.encode(),
        status=200,
    )

    df = extractor.extract_month("2023-04")

    assert isinstance(df, pd.DataFrame)
    assert "_source_month" in df.columns
    assert (df["_source_month"] == "2023-04").all()
    assert len(df) == 1  # one data row in _SAMPLE_CSV


# ── Tests: CKAN resource cache ────────────────────────────────────────────────

@responses_lib.activate
def test_resource_cache_avoids_repeated_ckan_calls(extractor, settings):
    """CKAN API is called only once even when downloading multiple months."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"

    resources = [
        _csv_resource("PCA_202301", "https://test.nhsbsa.net/pca_202301.csv"),
        _csv_resource("PCA_202302", "https://test.nhsbsa.net/pca_202302.csv"),
    ]
    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json=_ckan_payload(resources),
        status=200,
    )
    responses_lib.add(responses_lib.GET, resources[0]["url"], body=_SAMPLE_CSV.encode(), status=200)
    responses_lib.add(responses_lib.GET, resources[1]["url"], body=_SAMPLE_CSV.encode(), status=200)

    extractor.extract_month("2023-01")
    extractor.extract_month("2023-02")

    ckan_calls = [c for c in responses_lib.calls if "package_show" in c.request.url]
    assert len(ckan_calls) == 1, "CKAN API should be called exactly once (cached)"


# ── Tests: extract (multi-month) ──────────────────────────────────────────────

@responses_lib.activate
def test_extract_skips_failed_month_and_returns_rest(extractor, settings):
    """extract() logs and skips a month that 404s, returns the rest."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"
    good_url = "https://test.nhsbsa.net/pca_202303.csv"
    bad_url = "https://test.nhsbsa.net/pca_202304.csv"

    resources = [
        _csv_resource("PCA_202303", good_url),
        _csv_resource("PCA_202304", bad_url),
    ]
    responses_lib.add(responses_lib.GET, ckan_url, json=_ckan_payload(resources), status=200)
    responses_lib.add(responses_lib.GET, good_url, body=_SAMPLE_CSV.encode(), status=200)
    responses_lib.add(responses_lib.GET, bad_url, status=404)

    df = extractor.extract(["2023-03", "2023-04"])

    assert isinstance(df, pd.DataFrame)
    assert (df["_source_month"] == "2023-03").all()


@responses_lib.activate
def test_extract_raises_when_all_months_fail(extractor, settings):
    """extract() raises RuntimeError when every month fails."""
    ckan_url = f"{settings.nhsbsa_base_url}/api/3/action/package_show"
    responses_lib.add(
        responses_lib.GET,
        ckan_url,
        json={"success": False, "error": {"message": "not found"}},
        status=200,
    )

    with pytest.raises(RuntimeError):
        extractor.extract(["2023-01"])


def test_extract_raises_on_empty_list(extractor):
    """extract() raises ValueError for an empty year_months list."""
    with pytest.raises(ValueError, match="must not be empty"):
        extractor.extract([])
