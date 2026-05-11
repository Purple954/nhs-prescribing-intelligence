{% snapshot snap_icb_reference %}

{{
    config(
        target_schema='gold',
        strategy='check',
        unique_key='icb_ods_code',
        check_cols=['icb_name', 'nhs_region_name'],
        invalidate_hard_deletes=True
    )
}}

select
    icb_ods_code,
    icb_name,
    nhs_region_name
from {{ ref('silver_icb_reference') }}

{% endsnapshot %}
