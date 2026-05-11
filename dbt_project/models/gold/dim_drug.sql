{{
    config(materialized='table')
}}

select
    {{ generate_surrogate_key(['bnf_chem_code']) }}        as drug_key,
    bnf_chem_code,
    bnf_chem_name,
    bnf_chapter_code,
    bnf_chapter_plus_code,
    bnf_section_code,
    is_glp1_agonist,
    is_antidiabetic,
    drug_type

from {{ ref('silver_drug_reference') }}
