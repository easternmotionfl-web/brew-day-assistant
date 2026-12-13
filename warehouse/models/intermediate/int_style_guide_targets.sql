-- Our style names linked to each style guide's entry (styles.csv: ba_style, bjcp_style_id).
-- source_priority: BJCP first when you have it locally, BA otherwise.
select
    s.style,
    s.style_family,
    g.*,
    case g.source when 'BJCP' then 1 else 2 end as source_priority
from {{ ref('stg_styles') }} s
join {{ ref('stg_style_guides') }} g
  on (g.source = 'BA' and g.guide_style_id = s.ba_style)
  or (g.source = 'BJCP' and g.guide_style_id = s.bjcp_style_id)
