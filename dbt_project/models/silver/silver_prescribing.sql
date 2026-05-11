{{
    config(materialized='table')
}}

with source as (

    select * from {{ ref('bronze_prescribing_raw') }}

),

cleaned as (

    select
        trim(upper(icb_code))                          as icb_code,
        trim(icb_name)                                 as icb_name,

        trim(upper(bnf_chemical_substance))            as bnf_chem_code,
        trim(chemical_substance_bnf_descr)             as bnf_chem_name,

        trim(upper(bnf_code))                          as bnf_code,
        trim(bnf_description)                          as bnf_product_name,
        trim(bnf_chapter_plus_code)                    as bnf_chapter_plus_code,

        -- BNF hierarchy derived from the product code
        left(trim(upper(bnf_code)), 2)                 as bnf_chapter_code,
        left(trim(upper(bnf_code)), 4)                 as bnf_section_code,

        try_cast(total_items  as integer)              as items_dispensed,
        try_cast(total_quantity as decimal(18, 2))     as total_quantity,
        try_cast(actual_cost  as decimal(18, 2))       as actual_cost_gbp,
        try_cast(nic          as decimal(18, 2))       as net_ingredient_cost_gbp,

        trim(_source_month)                            as source_month

    from source

    where
        -- Remove rows missing the three join keys
        trim(icb_code)             is not null
        and trim(bnf_code)         is not null
        and trim(_source_month)    is not null
        -- Remove zero-item rows that appear in the raw file as section subtotals
        and try_cast(total_items as integer) > 0

)

select
    icb_code,
    icb_name,
    bnf_chem_code,
    bnf_chem_name,
    bnf_code,
    bnf_product_name,
    bnf_chapter_plus_code,
    bnf_chapter_code,
    bnf_section_code,
    items_dispensed,
    total_quantity,
    actual_cost_gbp,
    net_ingredient_cost_gbp,
    source_month                                       as _source_month,
    -- Deterministic row hash used for deduplication audits
    md5(concat_ws('|', icb_code, bnf_code, source_month)) as row_hash

from cleaned
