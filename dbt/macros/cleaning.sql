{# Small helpers so every staging model cleans values the same way. #}

{% macro clean_text(column) -%}
    nullif(trim({{ column }}), '')
{%- endmacro %}

{# 'YYYYMMDD' text to a date. Anything that is not a real date becomes null. #}
{% macro parse_date(column) -%}
    try_strptime(nullif(trim({{ column }}), ''), '%Y%m%d')::date
{%- endmacro %}

{# 'Y' -> true, 'N' -> false, anything else -> null. #}
{% macro yes_no(column) -%}
    case upper(trim({{ column }})) when 'Y' then true when 'N' then false end
{%- endmacro %}

{# Whole number, or null if the text is not one. #}
{% macro to_int(column) -%}
    try_cast(nullif(trim({{ column }}), '') as integer)
{%- endmacro %}
