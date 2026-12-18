{% macro prune_missing(source_model, keys) %}
    {# Input is a complete Silver release. Never use this hook on a partial feed. #}
        delete from {{ this }} as old
        where not exists (
            select 1 from {{ ref(source_model) }} as src
            where {% for key in keys %}src.{{ key }} = old.{{ key }}{% if not loop.last %} and {% endif %}{% endfor %}
        )
{% endmacro %}

{% macro changed_rows() %}
    {# The projection must match the existing table's column order and types. #}
    {% if is_incremental() %}
    except
    select * from {{ this }}
    {% endif %}
{% endmacro %}
