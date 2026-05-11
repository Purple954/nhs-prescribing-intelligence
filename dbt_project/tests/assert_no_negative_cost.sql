-- Fails if any row in fct_prescribing has a negative net_ingredient_cost_gbp.
-- Negative NIC values do not appear in the NHS BSA PCA monthly data;
-- a non-empty result indicates an upstream parsing or sign error.

select
    prescription_key,
    date_key,
    drug_key,
    icb_key,
    net_ingredient_cost_gbp
from {{ ref('fct_prescribing') }}
where net_ingredient_cost_gbp < 0
