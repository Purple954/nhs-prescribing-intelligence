# NHS Prescribing Intelligence Platform

An end-to-end analytics engineering solution built on publicly available NHS Business Services Authority prescription cost analysis data. Demonstrates the full analytics engineering stack: Python ingestion pipeline, DuckDB local warehouse, dbt transformation layers (bronze → silver → gold), dimensional modelling, data quality testing, and GitHub Actions CI.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                      NHS Prescribing Intelligence Platform                   │
└─────────────────────────────────────────────────────────────────────────────┘

  SOURCE                   INGESTION                  WAREHOUSE (DuckDB)
  ──────                   ─────────                  ──────────────────

  NHS BSA Open Data        Python pipeline            bronze schema
  PCA Monthly CSVs  ──►    extractor.py       ──►    bronze_prescribing_raw
  (Jan 2023–Dec 2024)      validator.py               (24 monthly loads,
  ~24 CSV files            loader.py                   idempotent append)
  Open Government Licence

                                                             │
                                                             ▼

                                                       dbt SILVER LAYER
                                                       ────────────────
                                                       silver_prescribing
                                                       silver_drug_reference
                                                       silver_icb_reference
                                                       (clean, standardise,
                                                        deduplicate, hash)

                                                             │
                                                             ▼

                                                       dbt GOLD LAYER
                                                       ──────────────
                                                       dim_date
                                                       dim_drug
                                                       dim_icb  (SCD Type 2)
                                                       fct_prescribing
                                                       (incremental fact table)

                                                             │
                                                             ▼

                                                       dbt MART LAYER
                                                       ─────────────
                                                       mart_glp1_trend
                                                       mart_icb_comparison
                                                       mart_drug_cost_drivers
                                                       (wide denormalised tables,
                                                        BI-ready)

                                                             │
                                                             ▼

                                                    Any BI tool / SQL client
                                                    (Metabase, Superset,
                                                     DBeaver, Evidence.dev)
```

---

## Business Questions

This platform is designed to answer five questions directly from the mart layer:

1. **GLP-1 trend** — How has GLP-1 prescribing (semaglutide, liraglutide, dulaglutide) changed across ICB regions since 2022?
2. **Cost drivers** — Which drugs are driving the biggest cost increases in NHS community prescribing?
3. **Antidiabetic variation** — What is the prescribing variation between ICB regions for antidiabetic drugs?
4. **Cost per item** — Which ICB regions have the highest cost per dispensed item?
5. **National trend** — How has total national prescribing volume and cost trended month over month?

---

## Tech Stack

| Component | Technology | Version |
|---|---|---|
| Warehouse | DuckDB | 1.1.3 |
| Transformation | dbt-core + dbt-duckdb | 1.8.7 / 1.8.4 |
| Ingestion | Python | 3.11+ |
| Data processing | pandas | 2.2.3 |
| Validation | Pydantic | 2.9.2 |
| CI/CD | GitHub Actions | ubuntu-latest |
| Code quality | Black + Ruff | 24.10.0 / 0.7.4 |
| Testing | pytest | 8.3.3 |

---

## Data Source

**NHS BSA Prescription Cost Analysis (PCA) Monthly Data**

- Publisher: NHS Business Services Authority
- URL: https://opendata.nhsbsa.net/dataset/prescription-cost-analysis-pca-monthly-data
- Coverage: Monthly CSV files for all drugs dispensed in community pharmacies in England
- Licence: Open Government Licence v3.0 — free to use and redistribute
- Key fields: ICB code, ICB name, BNF chemical substance code and name, BNF product code and name, BNF chapter, BNF section, items dispensed, net ingredient cost
- Volume: Approximately 300,000–400,000 rows per month across ~13,000 unique chemical substances

This project ingests 24 months of data (January 2023 to December 2024).

---

## Data Model

```
                    ┌──────────────────┐
                    │    dim_date      │
                    │──────────────────│
                    │ date_key  (PK)   │
                    │ year             │
                    │ month_number     │
                    │ month_name       │
                    │ quarter          │
                    │ financial_year   │
                    │ is_complete_month│
                    └────────┬─────────┘
                             │ date_key
                             │
┌──────────────────┐         │         ┌──────────────────────────────────┐
│    dim_drug      │         │         │          fct_prescribing          │
│──────────────────│         │         │──────────────────────────────────│
│ drug_key  (PK)   │◄────────┼─────────│ prescription_key  (PK surrogate) │
│ bnf_chem_code    │  drug_  │  date_  │ date_key           (FK)          │
│ bnf_chem_name    │  key    │  key    │ drug_key           (FK)          │
│ bnf_chapter_code │         │         │ icb_key            (FK)          │
│ bnf_section_code │         │         │ items_dispensed                   │
│ is_glp1_agonist  │         │         │ net_ingredient_cost_gbp          │
│ is_antidiabetic  │         │         │ cost_per_item_gbp                │
│ drug_type        │         └─────────┤                                  │
└──────────────────┘                   └──────────────┬───────────────────┘
                                                       │ icb_key
                                                       │
                    ┌──────────────────┐               │
                    │    dim_icb       │◄──────────────┘
                    │──────────────────│
                    │ icb_key  (PK)    │
                    │ icb_ods_code     │
                    │ icb_name         │
                    │ nhs_region_name  │
                    │ is_current_record│
                    └──────────────────┘

  Grain: fct_prescribing — one row per ICB × BNF chemical substance × month
```

**Mart tables** (wide, denormalised, BI-ready):

| Mart | Description | Grain |
|---|---|---|
| `mart_glp1_trend` | Monthly GLP-1 items and cost by ICB with MoM/YoY changes | ICB × month |
| `mart_icb_comparison` | 12-month summary per ICB with cost per item and GLP-1 share | ICB |
| `mart_drug_cost_drivers` | BNF sections ranked by cost growth vs prior financial year | BNF section × financial year |

---

## Key Engineering Decisions

1. **DuckDB as the warehouse** — embedded, file-based, zero-infrastructure, full SQL analytics. Ideal for a portfolio project and local development. See [decisions.md](docs/decisions.md#duckdb-as-the-warehouse-layer).
2. **ICB grain on the fact table** — balances analytical granularity with table size. Practice-level grain would produce ~10× more rows with limited additional value for ICB-level business questions. See [decisions.md](docs/decisions.md#icb-grain-vs-practice-grain).
3. **SCD Type 2 for dim_icb** — ICBs replaced STPs in July 2022. The snapshot preserves historical geography so pre-2022 prescribing data retains the correct organisational context. See [decisions.md](docs/decisions.md#scd-type-2-for-icb-dimension).
4. **Incremental materialisation on fct_prescribing** — monthly prescription data never changes after publication. Append-only incremental avoids re-processing 24 months of data on each dbt run. See [decisions.md](docs/decisions.md#incremental-materialisation-on-fct_prescribing).
5. **Mart layer as a separate gold sublayer** — separates stable dimensional models from analytical aggregates that change as business questions evolve. See [decisions.md](docs/decisions.md#mart-tables-as-a-separate-gold-layer).

---

## How to Run Locally

### Prerequisites

- Python 3.11+
- Git

### Setup

```bash
# Clone the repository
git clone https://github.com/Purple954/nhs-prescribing-intelligence.git
cd nhs-prescribing-intelligence

# Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment config
cp .env.example .env
# Edit .env — set DUCKDB_PATH and date range as needed

# Create data and log directories
mkdir -p data logs
```

### Run the full pipeline

```bash
# Ingest 24 months of data and run all dbt transformations
python setup.py

# Ingest only (skip dbt)
python setup.py --ingest-only

# dbt only (skip ingestion, data must already be in DuckDB)
python setup.py --dbt-only

# Ingest a specific number of months back from today
python setup.py --months-back 6
```

### Install dbt packages

```bash
cd dbt_project
dbt deps
```

### Run dbt manually

```bash
cd dbt_project

# Run all models
dbt run

# Run a specific layer
dbt run --select bronze
dbt run --select silver
dbt run --select gold

# Run a specific model
dbt run --select fct_prescribing
```

---

## How to Run Tests

### Python unit tests

```bash
# Run all ingestion tests
pytest ingestion/tests/ -v

# Run with coverage
pytest ingestion/tests/ -v --cov=ingestion --cov-report=term-missing
```

### dbt tests

```bash
cd dbt_project

# Run all tests
dbt test

# Run tests for a specific model
dbt test --select fct_prescribing
dbt test --select dim_drug

# Run only singular (custom) tests
dbt test --select test_type:singular

# Run only schema tests
dbt test --select test_type:generic
```

### Code quality

```bash
# Format
black ingestion/ setup.py

# Lint
ruff check ingestion/ setup.py
```

---

## Project Structure

```
nhs-prescribing-intelligence/
├── README.md                          # This file
├── requirements.txt                   # Pinned Python dependencies
├── .env.example                       # Environment variable template
├── .gitignore                         # Ignored files
├── setup.py                           # Pipeline orchestrator
│
├── docs/
│   ├── architecture.md                # Detailed architecture documentation
│   ├── data_dictionary.md             # Column-level documentation for all gold models
│   └── decisions.md                   # Architecture decision records
│
├── ingestion/
│   ├── __init__.py
│   ├── config.py                      # Environment-based configuration
│   ├── extractor.py                   # NHSBSAPrescribingExtractor class
│   ├── loader.py                      # DuckDBLoader class
│   ├── validator.py                   # PrescribingDataValidator class
│   └── tests/
│       ├── __init__.py
│       └── test_extractor.py          # Unit tests with mocked HTTP
│
├── dbt_project/
│   ├── dbt_project.yml                # dbt project configuration
│   ├── profiles.yml.example           # DuckDB profile template
│   ├── packages.yml                   # dbt-utils and dbt-expectations
│   ├── models/
│   │   ├── bronze/
│   │   │   ├── schema.yml
│   │   │   └── bronze_prescribing_raw.sql
│   │   ├── silver/
│   │   │   ├── schema.yml
│   │   │   ├── silver_prescribing.sql
│   │   │   ├── silver_drug_reference.sql
│   │   │   └── silver_icb_reference.sql
│   │   └── gold/
│   │       ├── schema.yml
│   │       ├── dim_date.sql
│   │       ├── dim_drug.sql
│   │       ├── dim_icb.sql
│   │       ├── fct_prescribing.sql
│   │       ├── mart_glp1_trend.sql
│   │       ├── mart_icb_comparison.sql
│   │       └── mart_drug_cost_drivers.sql
│   ├── snapshots/
│   │   └── snap_icb_reference.sql
│   ├── tests/
│   │   ├── assert_no_negative_items.sql
│   │   ├── assert_no_negative_cost.sql
│   │   └── assert_glp1_flag_valid.sql
│   ├── macros/
│   │   ├── generate_surrogate_key.sql
│   │   └── safe_divide.sql
│   ├── analyses/
│   │   └── glp1_national_trend.sql
│   └── seeds/
│       └── ci_prescribing_sample.csv
│
└── .github/
    └── workflows/
        └── dbt_ci.yml
```

---

## What Would Be Added With More Time

- **Practice-level ingestion** — the NHSBSA also publishes practice-level data. Joining to GP practice characteristics (list size, deprivation index) would enable patient-normalised prescribing rates.
- **Evidence.dev BI layer** — a lightweight, code-first BI tool that renders Markdown + SQL directly from the mart tables. Zero-infrastructure, deployable to GitHub Pages.
- **Incremental snapshot backfill** — the current ICB snapshot captures changes from the point of first run. A backfill script would reconstruct historical STP→ICB transitions from the NHS ODS change history.
- **dbt Semantic Layer** — exposing mart metrics via dbt metrics definitions for consistent cross-tool calculation of cost per item and GLP-1 share.
- **Great Expectations integration** — row-level anomaly detection to flag months where national total items or cost deviates significantly from the trailing 3-month average.
- **Alerting** — a lightweight script to post dbt test failures to a Slack channel or email, converting the CI gate into an operational monitoring tool.
