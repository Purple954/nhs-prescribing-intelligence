{% macro generate_surrogate_key(field_list) %}
    {#
        Generates a deterministic MD5 surrogate key from a list of column names.
        NULL values in any column are coerced to the literal string '__null__'
        before hashing so that NULL is treated as a distinct value rather than
        causing the entire key to be NULL.

        Usage:
            {{ generate_surrogate_key(['date_key', 'drug_key', 'icb_key']) }}
    #}
    md5(
        concat_ws(
            '|',
            {% for field in field_list %}
                coalesce(cast({{ field }} as varchar), '__null__')
                {%- if not loop.last %}, {% endif %}
            {% endfor %}
        )
    )
{% endmacro %}
