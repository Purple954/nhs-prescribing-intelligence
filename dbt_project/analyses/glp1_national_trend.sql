-- National GLP-1 prescribing trend, January 2023 to December 2024.
--
-- Answers: How has GLP-1 prescribing (semaglutide, liraglutide, dulaglutide)
-- changed nationally month over month since 2023?
--
-- Run with: dbt compile --select glp1_national_trend
-- then execute the compiled SQL against your DuckDB database.

select
    year_month,
    financial_year,

    sum(glp1_items)                                     as national_glp1_items,
    sum(glp1_cost_gbp)                                  as national_glp1_cost_gbp,
    sum(total_items)                                    as national_total_items,
    sum(total_cost_gbp)                                 as national_total_cost_gbp,

    round(
        sum(glp1_items) * 100.0 / nullif(sum(total_items), 0),
        4
    )                                                   as national_glp1_share_pct,

    sum(glp1_items) - lag(sum(glp1_items)) over (
        order by min(date_key)
    )                                                   as mom_glp1_items_change,

    round(
        (sum(glp1_items) - lag(sum(glp1_items)) over (order by min(date_key)))
        * 100.0
        / nullif(lag(sum(glp1_items)) over (order by min(date_key)), 0),
        2
    )                                                   as mom_glp1_items_pct_change

from {{ ref('mart_glp1_trend') }}
group by year_month, financial_year
order by year_month
