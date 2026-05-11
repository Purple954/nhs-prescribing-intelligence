{% macro safe_divide(numerator, denominator) %}
    {#
        Divides numerator by denominator, returning NULL instead of raising a
        division-by-zero error when the denominator is zero or NULL.

        Usage:
            {{ safe_divide('net_ingredient_cost_gbp', 'items_dispensed') }}
    #}
    case
        when {{ denominator }} = 0 or {{ denominator }} is null
            then null
        else {{ numerator }} / {{ denominator }}
    end
{% endmacro %}
