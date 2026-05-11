{{
    config(materialized='table')
}}

with latest as (

    select
        icb_code                                       as icb_ods_code,
        icb_name,
        row_number() over (
            partition by icb_code
            order by _source_month desc
        ) as rn

    from {{ ref('silver_prescribing') }}

),

deduped as (

    select
        icb_ods_code,
        icb_name
    from latest
    where rn = 1

),

with_region as (

    select
        icb_ods_code,
        icb_name,

        -- NHS England region derived from ODS code.
        -- Codes sourced from the NHS ODS portal (January 2023 onwards).
        case icb_ods_code
            when 'QHG' then 'North West'
            when 'QE1' then 'North West'
            when 'QYG' then 'North West'
            when 'QOP' then 'North East and Yorkshire'
            when 'QWO' then 'North East and Yorkshire'
            when 'QF7' then 'North East and Yorkshire'
            when 'QNQ' then 'North East and Yorkshire'
            when 'QUA' then 'Midlands'
            when 'QHL' then 'Midlands'
            when 'QGH' then 'Midlands'
            when 'QK1' then 'Midlands'
            when 'QMJ' then 'Midlands'
            when 'QT1' then 'Midlands'
            when 'QJM' then 'Midlands'
            when 'QR1' then 'Midlands'
            when 'QNX' then 'Midlands'
            when 'QNC' then 'Midlands'
            when 'QRL' then 'Midlands'
            when 'QM7' then 'East of England'
            when 'QSH' then 'East of England'
            when 'QJG' then 'East of England'
            when 'QMM' then 'East of England'
            when 'QH8' then 'East of England'
            when 'QN63'then 'East of England'
            when 'QUE' then 'South East'
            when 'QOC' then 'South East'
            when 'QVV' then 'South East'
            when 'QYY' then 'South East'
            when 'QXU' then 'London'
            when 'QMF' then 'London'
            when 'QRV' then 'London'
            when 'QKK' then 'London'
            when 'QMJ' then 'London'
            when 'QSL' then 'South West'
            when 'QT6' then 'South West'
            when 'QNQ' then 'South West'
            when 'QWE' then 'South West'
            when 'QJK' then 'South West'
            else 'Unknown Region'
        end                                            as nhs_region_name

    from deduped

)

select * from with_region
