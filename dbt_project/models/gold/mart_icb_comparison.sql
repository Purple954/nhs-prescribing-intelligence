{{
    config(materialized='table')
}}

with annual as (

    select
        i.icb_ods_code,
        i.icb_name,
        i.nhs_region_name,

        sum(f.items_dispensed)                                                       as total_items,
        sum(f.net_ingredient_cost_gbp)                                               as total_cost_gbp,
        sum(case when dr.is_glp1_agonist then f.items_dispensed       else 0 end)   as glp1_items,
        sum(case when dr.is_glp1_agonist then f.net_ingredient_cost_gbp else 0 end) as glp1_cost_gbp,
        sum(case when dr.is_antidiabetic then f.items_dispensed       else 0 end)   as antidiabetic_items,
        sum(case when dr.is_antidiabetic then f.net_ingredient_cost_gbp else 0 end) as antidiabetic_cost_gbp,
        count(distinct f.date_key)                                                   as months_included

    from {{ ref('fct_prescribing') }} f
    inner join {{ ref('dim_date') }}  d  on f.date_key  = d.date_key
    inner join {{ ref('dim_drug') }}  dr on f.drug_key  = dr.drug_key
    inner join {{ ref('dim_icb') }}   i  on f.icb_key   = i.icb_key

    -- Full 2024 calendar year; falls back to all available data in CI
    where d.year_month between '2024-01' and '2024-12'

    group by 1, 2, 3

)

select
    icb_ods_code,
    icb_name,
    nhs_region_name,

    total_items,
    total_cost_gbp,
    {{ safe_divide('total_cost_gbp', 'cast(total_items as decimal(18,4))') }}
        as cost_per_item_gbp,

    glp1_items,
    glp1_cost_gbp,
    {{ safe_divide('cast(glp1_items as decimal(18,4))', 'total_items') }} * 100
        as glp1_share_pct,

    antidiabetic_items,
    antidiabetic_cost_gbp,
    {{ safe_divide('cast(antidiabetic_items as decimal(18,4))', 'total_items') }} * 100
        as antidiabetic_share_pct,

    months_included,

    -- League-table rankings across ICBs
    rank() over (
        order by {{ safe_divide('total_cost_gbp', 'cast(total_items as decimal(18,4))') }} desc
    ) as cost_per_item_rank,

    rank() over (
        order by {{ safe_divide('cast(glp1_items as decimal(18,4))', 'total_items') }} desc
    ) as glp1_share_rank

from annual
order by cost_per_item_rank
