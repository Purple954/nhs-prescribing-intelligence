{{
    config(materialized='table')
}}

with latest_names as (

    -- Take the most recently seen name for each chemical substance code to
    -- resolve any minor variation in NHSBSA source descriptions over time.
    select
        bnf_chem_code,
        bnf_chem_name,
        bnf_chapter_code,
        bnf_chapter_plus_code,
        bnf_section_code,
        row_number() over (
            partition by bnf_chem_code
            order by _source_month desc
        ) as rn

    from {{ ref('silver_prescribing') }}

),

deduped as (

    select
        bnf_chem_code,
        bnf_chem_name,
        bnf_chapter_code,
        bnf_chapter_plus_code,
        bnf_section_code
    from latest_names
    where rn = 1

),

classified as (

    select
        bnf_chem_code,
        bnf_chem_name,
        bnf_chapter_code,
        bnf_chapter_plus_code,
        bnf_section_code,

        -- GLP-1 receptor agonists: BNF section 0601011
        case
            when bnf_section_code = '0601' and bnf_chem_code in (
                '0601011A0',  -- Exenatide
                '0601011D0',  -- Dulaglutide
                '0601011E0',  -- Liraglutide
                '0601011L0',  -- Semaglutide
                '0601011X0'   -- Tirzepatide
            ) then true
            else false
        end                                            as is_glp1_agonist,

        -- All antidiabetic drugs: BNF chapter 06, section 0601
        case
            when bnf_section_code = '0601' then true
            else false
        end                                            as is_antidiabetic,

        -- Broad therapeutic category from BNF chapter
        case bnf_chapter_code
            when '01' then 'Gastrointestinal'
            when '02' then 'Cardiovascular'
            when '03' then 'Respiratory'
            when '04' then 'Central Nervous System'
            when '05' then 'Infections'
            when '06' then 'Endocrine'
            when '07' then 'Obstetrics / Gynaecology'
            when '08' then 'Malignant Disease'
            when '09' then 'Nutrition / Blood'
            when '10' then 'Musculoskeletal'
            when '11' then 'Eye'
            when '12' then 'ENT'
            when '13' then 'Skin'
            when '14' then 'Immunological'
            else 'Other'
        end                                            as drug_type

    from deduped

)

select * from classified
