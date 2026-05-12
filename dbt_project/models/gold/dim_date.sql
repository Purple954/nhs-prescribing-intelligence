{{
    config(materialized='table')
}}

with date_spine as (

    select
        unnest(
            generate_series(
                date '2023-01-01',
                date '2024-12-01',
                interval '1 month'
            )
        )::date as month_start

),

enriched as (

    select
        cast(strftime(month_start, '%Y%m') as integer)     as date_key,
        strftime(month_start, '%Y-%m')                     as year_month,
        year(month_start)                                  as year,
        month(month_start)                                 as month_number,
        strftime(month_start, '%B')                        as month_name,
        strftime(month_start, '%b %Y')                     as month_short_label,
        ceil(month(month_start) / 3.0)::integer            as quarter,

        -- NHS financial year runs April to March: Apr 2023 to Mar 2024 = '2023/24'
        case
            when month(month_start) >= 4
                then cast(year(month_start) as varchar)
                     || '/'
                     || right(cast(year(month_start) + 1 as varchar), 2)
            else cast(year(month_start) - 1 as varchar)
                     || '/'
                     || right(cast(year(month_start) as varchar), 2)
        end                                                as financial_year,

        -- All months in the 2023-01 to 2024-12 window are complete calendar months
        true                                               as is_complete_month

    from date_spine

)

select * from enriched
order by date_key
