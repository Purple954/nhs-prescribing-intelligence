{{
    config(materialized='table')
}}

with section_annual as (

    select
        d.financial_year,
        dr.bnf_section_code,
        -- Take the most recently seen chapter label for display
        max(dr.bnf_chapter_plus_code)     as bnf_chapter_plus_code,

        sum(f.items_dispensed)            as total_items,
        sum(f.net_ingredient_cost_gbp)    as total_cost_gbp

    from {{ ref('fct_prescribing') }} f
    inner join {{ ref('dim_date') }}  d  on f.date_key = d.date_key
    inner join {{ ref('dim_drug') }}  dr on f.drug_key = dr.drug_key

    group by 1, 2

),

with_prior as (

    select
        *,
        lag(total_cost_gbp, 1) over (
            partition by bnf_section_code
            order by financial_year
        ) as prior_year_cost_gbp,

        lag(total_items, 1) over (
            partition by bnf_section_code
            order by financial_year
        ) as prior_year_items

    from section_annual

),

ranked as (

    select
        financial_year,
        bnf_section_code,
        bnf_chapter_plus_code,

        total_items,
        total_cost_gbp,
        prior_year_cost_gbp,
        prior_year_items,

        total_cost_gbp - prior_year_cost_gbp   as yoy_cost_change_gbp,
        total_items    - prior_year_items       as yoy_items_change,

        {{ safe_divide('cast(total_cost_gbp - prior_year_cost_gbp as decimal(18,4))', 'prior_year_cost_gbp') }} * 100
            as yoy_cost_pct_change,

        {{ safe_divide('cast(total_items - prior_year_items as decimal(18,4))', 'prior_year_items') }} * 100
            as yoy_items_pct_change,

        -- Rank by absolute cost within each financial year (most expensive first)
        rank() over (
            partition by financial_year
            order by total_cost_gbp desc
        ) as cost_rank,

        -- Rank by absolute cost growth within each financial year
        rank() over (
            partition by financial_year
            order by (total_cost_gbp - prior_year_cost_gbp) desc nulls last
        ) as cost_growth_rank

    from with_prior

)

select * from ranked
order by financial_year, cost_rank
