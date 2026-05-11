{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        unique_key='prescription_key'
    )
}}

with silver as (

    select
        _source_month,
        icb_code,
        bnf_chem_code,
        sum(items_dispensed)            as items_dispensed,
        sum(net_ingredient_cost_gbp)    as net_ingredient_cost_gbp

    from {{ ref('silver_prescribing') }}

    -- For incremental runs, skip months already loaded into the fact table
    {% if is_incremental() %}
    where cast(replace(_source_month, '-', '') as integer) not in (
        select distinct date_key from {{ this }}
    )
    {% endif %}

    group by _source_month, icb_code, bnf_chem_code

),

joined as (

    select
        {{ generate_surrogate_key(['sp._source_month', 'sp.icb_code', 'sp.bnf_chem_code']) }}
                                                            as prescription_key,
        dd.date_key,
        ddr.drug_key,
        di.icb_key,
        sp.items_dispensed,
        sp.net_ingredient_cost_gbp,
        {{ safe_divide('sp.net_ingredient_cost_gbp', 'sp.items_dispensed') }}
                                                            as cost_per_item_gbp

    from silver sp

    left join {{ ref('dim_date') }} dd
        on sp._source_month = dd.year_month

    left join {{ ref('dim_drug') }} ddr
        on sp.bnf_chem_code = ddr.bnf_chem_code

    left join {{ ref('dim_icb') }} di
        on sp.icb_code = di.icb_ods_code
        and di.is_current_record = true

)

select * from joined
