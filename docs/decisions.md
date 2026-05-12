# Architecture Decision Records

Eight decisions made during the design of the NHS Prescribing Intelligence Platform, with context and trade-offs recorded for future reference.

---

## 1. DuckDB as the Warehouse Layer

**Status:** Accepted

**Context**

The project needed an analytical warehouse that could run locally without infrastructure setup, support full SQL analytics including window functions and CTEs, and integrate naturally with dbt and Python. Cloud options (BigQuery, Snowflake, Redshift) require accounts, credentials, and incur costs.

**Decision**

Use DuckDB as an embedded, file-based analytical database. The warehouse is a single `.duckdb` file on disk.

**Consequences**

- Zero infrastructure: no servers, no cloud accounts, no running costs.
- Full SQL analytics: DuckDB supports window functions, CTEs, array functions, and `generate_series` out of the box.
- Columnar storage: queries over 24 months × ~350,000 rows per month run in seconds locally.
- Concurrency constraint: DuckDB allows only one writer at a time. This is acceptable for a batch pipeline that runs sequentially, but would require rethinking for multi-user or streaming use cases.
- Portfolio constraint: a production deployment at scale would likely migrate to a cloud warehouse. The DuckDB file can be uploaded to S3 and queried via MotherDuck with minimal code changes.

---

## 2. ICB Grain vs Practice Grain on the Fact Table

**Status:** Accepted

**Context**

The NHS BSA PCA dataset is published at the ICB × BNF product level. NHS BSA also publishes a practice-level dataset at the same frequency, which would enable patient-normalised prescribing rates by joining to GP practice list sizes.

**Decision**

Ingest and model at ICB grain. The five business questions (GLP-1 trend, cost drivers, antidiabetic variation, cost per item, national trend) are all answerable at ICB level. Practice-level data would produce approximately 10× more rows (7,000+ practices vs 42 ICBs) with limited additional analytical value for the questions in scope.

**Consequences**

- The fact table holds roughly 350,000 × 24 = ~8.4 million rows, manageable in DuckDB on a laptop.
- Practice-level analysis (e.g. deprivation-adjusted prescribing rates, GP-level outlier detection) is not possible from this dataset. This is noted in the README as an extension.
- If practice-level grain is added later, it would require a new fact table rather than changes to the existing one, since the dimensional model grain would change.

---

## 3. SCD Type 2 for the ICB Dimension

**Status:** Accepted

**Context**

Integrated Care Boards replaced Sustainability and Transformation Partnerships in July 2022. ICB names and boundaries can change as NHS reorganisations occur. Storing only the current ICB name would silently break historical analysis if an ICB is renamed or merged.

**Decision**

Implement SCD Type 2 on `dim_icb` using a dbt snapshot (`snap_icb_reference`). The snapshot tracks changes to `icb_name` and `nhs_region_name` and preserves historical versions with `valid_from` and `valid_to` timestamps. `fct_prescribing` joins to the current record (`is_current_record = true`) for new loads, preserving the correct organisational context for historical rows.

**Consequences**

- Historical prescribing data retains the ICB name that was current at the time of dispensing, even if the ICB is later renamed.
- The snapshot must be run before gold models on each pipeline execution. The CI workflow and `setup.py` both enforce this ordering.
- The current 2023-2024 dataset is entirely post-ICB transition, so there are no STP rows in the fact table. The SCD machinery exists to handle future changes.

---

## 4. Incremental Materialisation on fct_prescribing

**Status:** Accepted

**Context**

Monthly prescription data is immutable after publication: the NHS BSA does not revise historical months. Re-processing all 24 months of silver data on every dbt run is unnecessary work.

**Decision**

Materialise `fct_prescribing` as an `incremental` model with an `append` strategy. The incremental filter checks which `date_key` values already exist in the table and excludes those months from the current run. New months are appended without touching existing rows.

**Consequences**

- dbt run time for the gold layer falls from O(all months) to O(new months) once the initial load is complete.
- The `unique_key` on `prescription_key` does not trigger a merge/upsert in append mode; it exists for documentation and schema tests only. If a month is accidentally loaded twice, duplicate rows will appear. The idempotency guarantee lives in the Python loader's pre-insert check, not in dbt.
- A full refresh (`dbt run --full-refresh --select fct_prescribing`) rebuilds the table from scratch and is the correct remediation for any duplication.

---

## 5. Mart Tables as a Separate Gold Sublayer

**Status:** Accepted

**Context**

Wide denormalised aggregation tables (GLP-1 trend, ICB comparison, drug cost drivers) are useful for BI tools but combine data from multiple dimensions and apply business-specific window functions. Mixing them with the core dimensional model (dim/fct) creates a folder that changes at different rates and for different reasons.

**Decision**

Keep mart models in the `gold` schema but name them with a `mart_` prefix and describe them separately in documentation. The dbt folder is `models/gold/`. All marts depend on the `fct_prescribing` + dimension layer, not on silver directly.

**Consequences**

- The separation is logical (by prefix and documentation) rather than physical (same DuckDB schema).
- A future change to a business question only requires touching the relevant mart model; the stable dimensional layer is unaffected.
- If mart models proliferated significantly, splitting to a separate `mart` dbt folder and DuckDB schema would be the natural next step.

---

## 6. CKAN API for Download URL Discovery

**Status:** Accepted

**Context**

The NHSBSA open data portal is built on CKAN. Each monthly CSV file has a resource UUID in its download URL, and this UUID changes with each publication cycle. A hardcoded URL pattern (e.g. `https://opendata.nhsbsa.net/dataset/.../202301_PCA.csv`) would break whenever NHSBSA republishes or restructures the dataset.

**Decision**

Use the CKAN `package_show` API to retrieve the full list of resources for the dataset, then match the target month's YYYYMM string against resource names and URLs. The resource list is cached for the lifetime of the extractor instance.

**Consequences**

- The pipeline is resilient to NHSBSA infrastructure changes as long as the CKAN API remains available.
- One additional API call is made at the start of each pipeline run to retrieve the resource list. The cache means this is O(1) per run regardless of how many months are downloaded.
- If NHSBSA changes the resource naming convention significantly (e.g. stops including YYYYMM in the resource name or URL), the `_find_resource_url` method will raise a `ValueError` with a clear message rather than silently downloading the wrong file.

---

## 7. Pydantic v2 for Ingestion Validation

**Status:** Accepted

**Context**

The ingestion pipeline downloads CSV files from an external source. Without validation, schema changes (renamed columns, new column order, changed data types) would propagate silently into the bronze layer and surface as cryptic SQL errors in dbt.

**Decision**

Use Pydantic v2 to validate the schema and content of each downloaded DataFrame before it is written to DuckDB. The `PrescribingDataValidator` checks for required columns, non-negative item counts and costs, and ICB code format. Validation errors raise a `ValidationError` with the month and column that failed.

**Consequences**

- Schema drift from the NHS BSA source is caught at the bronze boundary with an actionable error message.
- The required column list is a maintenance burden: if NHS BSA adds or renames a column, the validator must be updated. This is preferable to silent breakage.
- The validator is strict about column presence but lenient about ICB code format (invalid codes are warnings, not errors), since the source data legitimately contains pseudo-codes for unidentified prescribers.

---

## 8. dbt Seed Data for CI (No Live Downloads)

**Status:** Accepted

**Context**

CI must be reproducible, fast, and free of external dependencies. Running the full Python ingestion pipeline in CI would require live HTTP calls to the NHSBSA API, which introduces flakiness, download latency (~24 × 10 MB files), and a dependency on an external service that may be unavailable.

**Decision**

Generate a 1,000-row synthetic CSV (`ci_prescribing_sample.csv`) with realistic ICB codes, BNF codes, items, and costs, and load it via `dbt seed`. The bronze model accepts a `use_ci_seed` variable that switches its source from the live DuckDB table to the seed. The CI workflow passes `--vars '{"use_ci_seed": true}'` to all dbt commands.

**Consequences**

- CI runs in under two minutes with no network calls beyond package installation.
- The seed data covers all ICBs and drug types needed to exercise every dbt model and test, including GLP-1 flag tests.
- The seed does not test the Python ingestion layer end-to-end against the live NHSBSA API. That integration test must be run manually and is documented in the README.
