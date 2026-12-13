-- One row per (batch, style guide, stat): your measured value against the guide's range.
-- Educational, not a judging tool: 'below' / 'within' / 'above' says where the beer landed.
with batch_values as (
    select
        b.batch_id,
        b.style,
        b.actual_og,
        b.actual_fg,
        {{ abv('b.actual_og', 'b.actual_fg') }} as actual_abv,
        h.estimated_ibu,
        g.srm
    from {{ ref('stg_batches') }} b
    left join {{ ref('int_batch_grain_bill') }} g using (batch_id)
    left join {{ ref('int_batch_hops_summary') }} h using (batch_id)
),

long as (
    select v.batch_id, t.source, t.source_priority, t.guide_style_id, t.guide_style, x.*
    from batch_values v
    join {{ ref('int_style_guide_targets') }} t using (style)
    cross join lateral (
        select 'OG' as stat, 1 as stat_order, v.actual_og as actual, t.og_low as low, t.og_high as high
        union all select 'FG', 2, v.actual_fg, t.fg_low, t.fg_high
        union all select 'ABV', 3, v.actual_abv, t.abv_low, t.abv_high
        union all select 'IBU', 4, v.estimated_ibu, t.ibu_low, t.ibu_high
        union all select 'SRM', 5, v.srm, t.srm_low, t.srm_high
    ) x
)

select
    *,
    {{ range_status('actual', 'low', 'high') }} as status,
    case when low is not null or high is not null then {{ fmt_range('stat', 'low', 'high') }} end as range_text
from long
