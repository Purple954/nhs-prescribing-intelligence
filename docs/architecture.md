# Architecture

Detailed technical documentation for the NHS Prescribing Intelligence Platform.

---

## Overview

The platform is a batch analytics pipeline that ingests monthly NHS prescription data from a public API, stores it in a local DuckDB warehouse, and transforms it through bronze → silver → gold layers using dbt. The output is a set of mart tables ready for BI tools or direct SQL analysis.

---

## Data Source

**NHS BSA Prescription Cost Analysis (PCA) Monthly Data**

The NHS Business Services Authority publishes monthly CSVs covering all drugs dispensed through community pharmacies in England. Each file contains approximately 300,000–400,000 rows at the ICB × BNF product level.

The dataset is hosted on an NHSBSA-managed CKAN portal. Download URLs are not stable across publication cycles, so the ingestion layer uses the CKAN `package_show` API to discover the correct URL for each requested month at runtime.

---

## Ingestion Layer

The Python ingestion pipeline lives in `ingestion/` and comprises three classes:

### NHSBSAPrescribingExtractor (`extractor.py`)

Handles all HTTP communication with the NHSBSA portal.

1. Calls the CKAN API once per pipeline run to retrieve the list of dataset resources. The response is cached on the extractor instance.
2. Matches the requested YYYYMM string against resource names and URLs to find the correct CSV download link.
3. Downloads the CSV with configurable timeout and exponential backoff retry logic (retries on 5xx and connection errors; fails immediately on 4xx).
4. Returns a pandas DataFrame with all source columns preserved as strings, plus a `_source_month` column.

### PrescribingDataValidator (`validator.py`)

Validates each DataFrame at the bronze boundary before it touches the warehouse.

- Checks all twelve required source columns are present.
- Checks `TOTAL_ITEMS` and `NIC` contain no negative values.
- Checks `ICB_CODE` matches the three-character ODS code format.
- Invalid ICB codes (pseudo-codes for unidentified prescribers) are logged as warnings rather than errors, since the NHS BSA source legitimately includes them.

### DuckDBLoader (`loader.py`)

Writes validated DataFrames to the DuckDB bronze layer.

- Creates the `bronze` schema and `bronze_prescribing_raw` table on first run.
- Performs an idempotency check: if rows for a given `_source_month` already exist, the load is skipped.
- Exposes `loaded_months()` for the orchestrator to skip already-loaded months without downloading them.

### Pipeline Orchestrator (`setup.py`)

CLI entry point supporting three modes:

| Flag | Behaviour |
|---|---|
| *(none)* | Full pipeline: ingest + dbt deps + dbt run + dbt test |
| `--ingest-only` | Download and load only; skip dbt |
| `--dbt-only` | dbt only; data must already be in DuckDB |
| `--months-back N` | Ingest the last N complete calendar months |

Exit codes: 0 = complete success, 1 = partial (some months skipped, dbt ran), 2 = total failure.

---

## Warehouse Layer (DuckDB)

A single file at `./data/nhs_prescribing.duckdb` holds all three schemas.

| Schema | Populated by | Content |
|---|---|---|
| `bronze` | Python loader | Raw source data, all columns as VARCHAR |
| `silver` | dbt | Typed, cleaned, deduplicated reference and fact data |
| `gold` | dbt | Dimensional model, incremental fact table, mart aggregations |

---

## dbt Transformation Layers

### Bronze (`models/bronze/`)

A single view (`bronze_prescribing_raw`) that acts as a passthrough over the raw loaded table. In CI, a `use_ci_seed` variable redirects it to the synthetic seed data. No transformations are applied at this layer.

### Silver (`models/silver/`)

Three tables materialised on each dbt run:

- **`silver_prescribing`** — Casts all VARCHAR source columns to appropriate types, derives `bnf_chapter_code` and `bnf_section_code` from the BNF code, and filters zero-item rows. Adds a `row_hash` for deduplication audits.
- **`silver_drug_reference`** — Deduplicated chemical substance reference, one row per BNF chem code. Derives `is_glp1_agonist`, `is_antidiabetic`, and `drug_type` from BNF section and substance code.
- **`silver_icb_reference`** — Deduplicated ICB reference with `nhs_region_name` derived from the ODS code lookup.

### Snapshot (`snapshots/`)

`snap_icb_reference` implements SCD Type 2 over `silver_icb_reference` using dbt's `check` strategy. It tracks changes to `icb_name` and `nhs_region_name` and preserves historical versions with `dbt_valid_from` / `dbt_valid_to` timestamps. The snapshot must be run after silver and before the gold models that depend on `dim_icb`.

### Gold — Dimensions (`models/gold/`)

Three dimension tables:

- **`dim_date`** — 24-row calendar spine (one row per month) generated from DuckDB's `generate_series`. Includes financial year and quarter.
- **`dim_drug`** — BNF chemical substance dimension with MD5 surrogate key and GLP-1 / antidiabetic classification flags.
- **`dim_icb`** — ICB dimension read from the SCD Type 2 snapshot. Each version has a surrogate key; `is_current_record = true` identifies the active row.

### Gold — Fact Table

- **`fct_prescribing`** — Incremental, append-only fact table at ICB × BNF chemical substance × month grain. Aggregates from product-level silver to chemical-substance level and joins to all three dimensions to resolve surrogate keys. On incremental runs, months already represented in `date_key` are skipped.

### Gold — Marts

Three wide denormalised tables for direct BI consumption:

- **`mart_glp1_trend`** — Monthly GLP-1 prescribing by ICB with MoM and YoY window function calculations.
- **`mart_icb_comparison`** — Annual summary per ICB with cost per item and GLP-1 share league tables.
- **`mart_drug_cost_drivers`** — BNF section cost ranked by total spend and YoY growth within each NHS financial year.

### Macros

| Macro | Purpose |
|---|---|
| `generate_surrogate_key(field_list)` | Generates MD5 hash over pipe-delimited coalesced fields. NULLs coerce to `'__null__'` so they hash as a distinct value. |
| `safe_divide(numerator, denominator)` | Returns NULL instead of raising division-by-zero when denominator is 0 or NULL. |

---

## Testing Strategy

Tests run at two levels.

### Python unit tests (`ingestion/tests/`)

12 tests using `pytest` and the `responses` library for mocked HTTP. Cover:
- CKAN resource URL discovery (by name and URL)
- Non-CSV resource filtering
- 4xx errors not retried; 5xx errors retried up to `http_max_retries`
- Max retries exhausted raises RuntimeError
- `extract_month` returns a correctly shaped DataFrame
- CKAN API cache (called once regardless of months downloaded)
- Partial failure handling in `extract()`
- Empty year_months list raises ValueError

### dbt tests (`dbt_project/tests/` and `schema.yml` files)

Generic schema tests (not_null, unique, accepted_values, relationships, dbt_expectations ranges) are declared in schema.yml files across all layers. Total: 45+ tests.

Three custom singular tests return rows that indicate failures:
- `assert_no_negative_items.sql` — fct_prescribing rows with items_dispensed < 0
- `assert_no_negative_cost.sql` — fct_prescribing rows with net_ingredient_cost_gbp < 0
- `assert_glp1_flag_valid.sql` — dim_drug rows where the GLP-1 flag disagrees with the BNF code

---

## CI/CD (`.github/workflows/dbt_ci.yml`)

GitHub Actions workflow triggered on push and pull request to main.

**Steps:**
1. Install Python 3.11 and pip dependencies
2. Run Python unit tests (`pytest ingestion/tests/`)
3. Write a CI `profiles.yml` pointing to a temporary DuckDB file
4. `dbt seed` — loads `ci_prescribing_sample.csv` (1,000 synthetic rows, no live downloads)
5. `dbt run --select bronze silver` — materialises bronze view and silver tables
6. `dbt snapshot` — runs `snap_icb_reference` against silver ICB reference
7. `dbt run --select gold` — materialises dimensions, fact, and marts
8. `dbt test` — runs all generic and singular tests

All dbt commands pass `--vars '{"use_ci_seed": true}'`, which redirects `bronze_prescribing_raw` to the seed. On failure, dbt logs and `run_results.json` are uploaded as workflow artefacts.

---

## Local Development Sequence

```
python setup.py                    # full pipeline (ingest + dbt)
python setup.py --months-back 3   # ingest last 3 months, then dbt
python setup.py --dbt-only         # dbt only, reuse existing bronze data
```

For iterating on dbt models without re-running ingestion:

```
cd dbt_project
dbt run --select silver            # re-run silver only
dbt run --select fct_prescribing --full-refresh  # rebuild fact table
dbt test --select dim_drug         # test a single model
```
