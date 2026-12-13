{% test dbt_utils_free_unique_combo(model, columns) %}
{#- Fails on any duplicate combination of `columns` (no dbt_utils dependency needed). -#}
select {{ columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}
