-- Long-format comparison of every batch against every style guide you have, stat by stat.
select
    c.batch_id,
    f.batch_name,
    f.style,
    f.brew_date,
    c.source,
    c.guide_style,
    c.stat,
    c.stat_order,
    c.actual,
    c.low,
    c.high,
    c.range_text,
    c.status
from {{ ref('int_batch_style_checks') }} c
join {{ ref('fct_batches') }} f using (batch_id)
order by c.batch_id, c.source, c.stat_order
