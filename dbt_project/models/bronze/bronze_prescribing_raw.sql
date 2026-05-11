{{
    config(materialized='view')
}}

{#
    In production: reads from the DuckDB table written by the Python loader.
    In CI:         reads from the dbt seed (no real downloads required).
#}
{% if var('use_ci_seed', false) %}

select * from {{ ref('ci_prescribing_sample') }}

{% else %}

select * from {{ source('bronze', 'bronze_prescribing_raw') }}

{% endif %}
