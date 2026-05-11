-- Fails if any row in fct_prescribing has a negative items_dispensed value.
-- The NHS BSA source data should never contain negative item counts;
-- a non-empty result indicates a data quality or casting problem upstream.

select
    prescription_key,
    date_key,
    drug_key,
    icb_key,
    items_dispensed
from {{ ref('fct_prescribing') }}
where items_dispensed < 0
