{{
    config(materialized='table')
}}

with monthly_base as (

    select
        f.date_key,
        d.year_month,
        d.year,
        d.month_number,
        d.financial_year,
        i.icb_ods_code,
        i.icb_name,
        i.nhs_region_name,

        sum(case when dr.is_glp1_agonist then f.items_dispensed       else 0 end) as glp1_items,
        sum(case when dr.is_glp1_agonist then f.net_ingredient_cost_gbp else 0 end) as glp1_cost_gbp,
        sum(f.items_dispensed)                                                       as total_items,
        sum(f.net_ingredient_cost_gbp)                                               as total_cost_gbp

    from {{ ref('fct_prescribing') }} f
    inner join {{ ref('dim_date') }}  d  on f.date_key  = d.date_key
    inner join {{ ref('dim_drug') }}  dr on f.drug_key  = dr.drug_key
    inner join {{ ref('dim_icb') }}   i  on f.icb_key   = i.icb_key

    group by 1, 2, 3, 4, 5, 6, 7, 8

),

with_lag as (

    select
        *,
        lag(glp1_items,    1)  over (partition by icb_ods_code order by date_key) as prev_month_glp1_items,
        lag(glp1_cost_gbp, 1)  over (partition by icb_ods_code order by date_key) as prev_month_glp1_cost_gbp,
        lag(glp1_items,   12)  over (partition by icb_ods_code order by date_key) as prev_year_glp1_items,
        lag(glp1_cost_gbp,12)  over (partition by icb_ods_code order by date_key) as prev_year_glp1_cost_gbp

    from monthly_base

)

select
    date_key,
    year_month,
    year,
    month_number,
    financial_year,
    icb_ods_code,
    icb_name,
    nhs_region_name,

    glp1_items,
    glp1_cost_gbp,
    total_items,
    total_cost_gbp,

    {{ safe_divide('cast(glp1_items as decimal(18,4))', 'total_items') }} * 100
        as glp1_share_pct,

    -- Month-on-month absolute changes
    glp1_items    - prev_month_glp1_items     as mom_glp1_items_change,
    glp1_cost_gbp - prev_month_glp1_cost_gbp  as mom_glp1_cost_change_gbp,

    -- Month-on-month percentage changes
    {{ safe_divide('cast(glp1_items - prev_month_glp1_items as decimal(18,4))', 'prev_month_glp1_items') }} * 100
        as mom_glp1_items_pct_change,

    -- Year-on-year absolute changes
    glp1_items    - prev_year_glp1_items      as yoy_glp1_items_change,
    glp1_cost_gbp - prev_year_glp1_cost_gbp   as yoy_glp1_cost_change_gbp,

    -- Year-on-year percentage changes
    {{ safe_divide('cast(glp1_items - prev_year_glp1_items as decimal(18,4))', 'prev_year_glp1_items') }} * 100
        as yoy_glp1_items_pct_change,
    {{ safe_divide('cast(glp1_cost_gbp - prev_year_glp1_cost_gbp as decimal(18,4))', 'prev_year_glp1_cost_gbp') }} * 100
        as yoy_glp1_cost_pct_change

from with_lag
order by icb_ods_code, date_key
