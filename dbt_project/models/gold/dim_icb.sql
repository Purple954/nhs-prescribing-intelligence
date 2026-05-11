{{
    config(materialized='table')
}}

select
    {{ generate_surrogate_key(['icb_ods_code', 'dbt_valid_from']) }} as icb_key,
    icb_ods_code,
    icb_name,
    nhs_region_name,
    dbt_valid_from                                         as valid_from,
    dbt_valid_to                                           as valid_to,
    case when dbt_valid_to is null then true else false end as is_current_record

from {{ ref('snap_icb_reference') }}
