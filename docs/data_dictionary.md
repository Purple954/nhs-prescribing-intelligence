# Data Dictionary

Column-level documentation for all gold-layer models. Silver and bronze columns are described in `dbt_project/models/*/schema.yml`.

---

## dim_date

Calendar dimension. One row per calendar month covering January 2023 to December 2024.

| Column | Type | Description |
|---|---|---|
| `date_key` | INTEGER | Surrogate key in YYYYMM format (e.g. 202301). Join key for fct_prescribing. |
| `year_month` | VARCHAR | Month as a YYYY-MM string (e.g. 2023-01). Human-readable join key. |
| `year` | INTEGER | Calendar year (2023 or 2024). |
| `month_number` | INTEGER | Calendar month number, 1-12. |
| `month_name` | VARCHAR | Full month name (e.g. January). |
| `month_short_label` | VARCHAR | Abbreviated label for charts (e.g. Jan 2023). |
| `quarter` | INTEGER | Calendar quarter, 1-4. |
| `financial_year` | VARCHAR | NHS financial year in YYYY/YY format. The NHS year runs April to March: April 2023 to March 2024 = 2023/24. |
| `is_complete_month` | BOOLEAN | True for all months in the ingestion window. Useful for filtering partial months when the window is extended. |

---

## dim_drug

BNF chemical substance dimension. One row per unique BNF chemical substance code.

| Column | Type | Description |
|---|---|---|
| `drug_key` | VARCHAR | MD5 surrogate key derived from `bnf_chem_code`. |
| `bnf_chem_code` | VARCHAR | BNF chemical substance code (natural key). Nine characters, e.g. 0601011L0. |
| `bnf_chem_name` | VARCHAR | Chemical substance name as used in the most recent NHS BSA publication. |
| `bnf_chapter_code` | VARCHAR | Two-character BNF chapter code derived from the first two characters of `bnf_chem_code`. |
| `bnf_chapter_plus_code` | VARCHAR | Full chapter label including name (e.g. 06: Endocrine system). |
| `bnf_section_code` | VARCHAR | Four-character BNF section code derived from the first four characters of `bnf_chem_code`. |
| `is_glp1_agonist` | BOOLEAN | True if the substance is a GLP-1 receptor agonist. Covers semaglutide (0601011L0), liraglutide (0601011E0), dulaglutide (0601011D0), exenatide (0601011A0), and tirzepatide (0601011X0). |
| `is_antidiabetic` | BOOLEAN | True if the substance belongs to BNF section 0601 (drugs used in diabetes). All GLP-1 agonists are also antidiabetics. |
| `drug_type` | VARCHAR | Broad therapeutic category derived from BNF chapter (e.g. Cardiovascular, Endocrine, Infections). |

---

## dim_icb

ICB geography dimension implementing SCD Type 2. Multiple rows may exist per ICB ODS code if the ICB name or region changed. `is_current_record = true` identifies the active version.

| Column | Type | Description |
|---|---|---|
| `icb_key` | VARCHAR | MD5 surrogate key derived from `icb_ods_code` and `valid_from`. Unique per version. |
| `icb_ods_code` | VARCHAR | ICB ODS code (natural key), three characters (e.g. QHG). |
| `icb_name` | VARCHAR | ICB name as at `valid_from`. |
| `nhs_region_name` | VARCHAR | NHS England region. One of: North West, North East and Yorkshire, Midlands, East of England, South East, London, South West. |
| `valid_from` | TIMESTAMP | Timestamp when this version of the ICB record became active (populated by dbt snapshot). |
| `valid_to` | TIMESTAMP | Timestamp when this version was superseded. NULL for the current record. |
| `is_current_record` | BOOLEAN | True for the active version of each ICB. fct_prescribing joins on `icb_ods_code AND is_current_record = true`. |

---

## fct_prescribing

Incremental fact table. Grain: one row per ICB × BNF chemical substance × calendar month. Aggregated from the product-level silver_prescribing table (multiple BNF product codes roll up to one chemical substance).

| Column | Type | Description |
|---|---|---|
| `prescription_key` | VARCHAR | MD5 surrogate key derived from `_source_month`, `icb_code`, and `bnf_chem_code`. Unique per row. |
| `date_key` | INTEGER | Foreign key to `dim_date.date_key`. |
| `drug_key` | VARCHAR | Foreign key to `dim_drug.drug_key`. |
| `icb_key` | VARCHAR | Foreign key to `dim_icb.icb_key` (current record). |
| `items_dispensed` | INTEGER | Total prescription items dispensed for this ICB × drug × month across all BNF product codes for the chemical substance. Always > 0. |
| `net_ingredient_cost_gbp` | DECIMAL(18,2) | Net ingredient cost (NIC) in GBP. The reimbursement cost before pharmacy contract adjustments. Always >= 0. |
| `cost_per_item_gbp` | DECIMAL(18,4) | Net ingredient cost divided by items dispensed. NULL if items_dispensed is 0 (should not occur given the > 0 filter in silver). |

---

## mart_glp1_trend

Monthly GLP-1 prescribing trend by ICB. Grain: one row per ICB × calendar month. MoM and YoY columns are NULL for the first period (or first twelve periods for YoY) per ICB.

| Column | Type | Description |
|---|---|---|
| `date_key` | INTEGER | YYYYMM integer, joins to dim_date. |
| `year_month` | VARCHAR | Month in YYYY-MM format. |
| `year` | INTEGER | Calendar year. |
| `month_number` | INTEGER | Calendar month number. |
| `financial_year` | VARCHAR | NHS financial year (e.g. 2023/24). |
| `icb_ods_code` | VARCHAR | ICB ODS code. |
| `icb_name` | VARCHAR | ICB name. |
| `nhs_region_name` | VARCHAR | NHS England region. |
| `glp1_items` | INTEGER | GLP-1 receptor agonist items dispensed by this ICB in this month. |
| `glp1_cost_gbp` | DECIMAL | NIC for GLP-1 items in GBP. |
| `total_items` | INTEGER | All items dispensed by this ICB in this month. |
| `total_cost_gbp` | DECIMAL | NIC for all items in GBP. |
| `glp1_share_pct` | DECIMAL | GLP-1 items as a percentage of total items (0-100). |
| `mom_glp1_items_change` | INTEGER | Absolute change in GLP-1 items vs prior month. NULL for first month per ICB. |
| `mom_glp1_cost_change_gbp` | DECIMAL | Absolute change in GLP-1 NIC vs prior month. |
| `mom_glp1_items_pct_change` | DECIMAL | Percentage change in GLP-1 items vs prior month. |
| `yoy_glp1_items_change` | INTEGER | Absolute change in GLP-1 items vs same month prior year. NULL for first 12 months per ICB. |
| `yoy_glp1_cost_change_gbp` | DECIMAL | Absolute change in GLP-1 NIC vs same month prior year. |
| `yoy_glp1_items_pct_change` | DECIMAL | Percentage change in GLP-1 items vs same month prior year. |
| `yoy_glp1_cost_pct_change` | DECIMAL | Percentage change in GLP-1 NIC vs same month prior year. |

---

## mart_icb_comparison

Annual summary per ICB for the 2024 calendar year. One row per ICB. Includes cost per item and GLP-1 share rankings across all ICBs.

| Column | Type | Description |
|---|---|---|
| `icb_ods_code` | VARCHAR | ICB ODS code (primary key for this mart). |
| `icb_name` | VARCHAR | ICB name. |
| `nhs_region_name` | VARCHAR | NHS England region. |
| `total_items` | INTEGER | All items dispensed in the period. |
| `total_cost_gbp` | DECIMAL | Total NIC in GBP. |
| `cost_per_item_gbp` | DECIMAL | Total NIC divided by total items. A proxy for the average cost-intensity of prescribing. |
| `glp1_items` | INTEGER | GLP-1 items dispensed. |
| `glp1_cost_gbp` | DECIMAL | NIC for GLP-1 items. |
| `glp1_share_pct` | DECIMAL | GLP-1 items as a percentage of total items. |
| `antidiabetic_items` | INTEGER | All antidiabetic (BNF section 0601) items dispensed. |
| `antidiabetic_cost_gbp` | DECIMAL | NIC for antidiabetic items. |
| `antidiabetic_share_pct` | DECIMAL | Antidiabetic items as a percentage of total items. |
| `months_included` | INTEGER | Number of distinct calendar months in the summary (12 for a full year). |
| `cost_per_item_rank` | INTEGER | ICB rank by cost per item, 1 = highest cost per item nationally. |
| `glp1_share_rank` | INTEGER | ICB rank by GLP-1 share, 1 = highest GLP-1 share nationally. |

---

## mart_drug_cost_drivers

BNF section-level cost aggregated by NHS financial year. Grain: one row per BNF section × financial year. Supports ranking sections by cost and by year-on-year cost growth.

| Column | Type | Description |
|---|---|---|
| `financial_year` | VARCHAR | NHS financial year (e.g. 2023/24). |
| `bnf_section_code` | VARCHAR | Four-character BNF section code (natural key within a financial year). |
| `bnf_chapter_plus_code` | VARCHAR | Full chapter label (e.g. 06: Endocrine system) for display. |
| `total_items` | INTEGER | Items dispensed across all ICBs for this section and year. |
| `total_cost_gbp` | DECIMAL | Total NIC in GBP for this section and year. |
| `prior_year_cost_gbp` | DECIMAL | Total NIC for the same section in the prior financial year. NULL for the first year. |
| `prior_year_items` | INTEGER | Items for the same section in the prior financial year. NULL for the first year. |
| `yoy_cost_change_gbp` | DECIMAL | Absolute NIC change vs prior year. NULL for the first year. |
| `yoy_items_change` | INTEGER | Absolute items change vs prior year. NULL for the first year. |
| `yoy_cost_pct_change` | DECIMAL | Percentage NIC change vs prior year. NULL for the first year or when prior_year_cost_gbp is 0. |
| `yoy_items_pct_change` | DECIMAL | Percentage items change vs prior year. |
| `cost_rank` | INTEGER | Rank of this section by total cost within the financial year. 1 = highest spend. |
| `cost_growth_rank` | INTEGER | Rank of this section by absolute YoY cost growth within the financial year. 1 = fastest growing. NULL for the first year. |
