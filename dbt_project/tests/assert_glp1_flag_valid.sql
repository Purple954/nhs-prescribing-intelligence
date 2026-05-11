-- Fails if any known GLP-1 agonist BNF code is not flagged as is_glp1_agonist=true
-- in dim_drug, or if any drug outside the GLP-1 subsection (0601011) is incorrectly
-- flagged.

with expected_glp1 as (

    select unnest([
        '0601011A0',  -- Exenatide
        '0601011D0',  -- Dulaglutide
        '0601011E0',  -- Liraglutide
        '0601011L0',  -- Semaglutide
        '0601011X0'   -- Tirzepatide
    ]) as bnf_chem_code

),

known_glp1_not_flagged as (

    -- GLP-1 codes present in the data that are NOT flagged (false negatives)
    select
        d.bnf_chem_code,
        d.bnf_chem_name,
        'expected is_glp1_agonist=true but flag is false' as failure_reason
    from expected_glp1 e
    inner join {{ ref('dim_drug') }} d
        on e.bnf_chem_code = d.bnf_chem_code
    where d.is_glp1_agonist = false

),

non_glp1_incorrectly_flagged as (

    -- Drugs flagged as GLP-1 whose BNF code does not belong to subsection 0601011
    -- (GLP-1 agonist chemical substance codes all begin with '0601011')
    select
        bnf_chem_code,
        bnf_chem_name,
        'is_glp1_agonist=true but bnf_chem_code does not start with 0601011' as failure_reason
    from {{ ref('dim_drug') }}
    where is_glp1_agonist = true
      and left(bnf_chem_code, 7) != '0601011'

)

select * from known_glp1_not_flagged
union all
select * from non_glp1_incorrectly_flagged
