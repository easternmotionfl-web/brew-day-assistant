-- Per batch: how it compares with its style guide (BJCP if present locally, else BA).
with per_source as (
    select
        batch_id,
        source,
        source_priority,
        any_value(guide_style_id)                         as guide_style_id,
        any_value(guide_style)                            as guide_style,
        count(status)                                     as stats_checked,
        count(*) filter (where status = 'within')         as stats_in_range,
        string_agg(case when status in ('below', 'above')
                        then stat || ' ' || status || ' ' || range_text end, '; ' order by stat_order) as notes
    from {{ ref('int_batch_style_checks') }}
    group by 1, 2, 3
)

select *
from per_source
where stats_checked > 0
qualify row_number() over (partition by batch_id order by source_priority) = 1
