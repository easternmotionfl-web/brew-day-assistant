-- Recipe-builder reference data: every style has a grain bill summing to 100% of known fermentables
-- (each within its typical max share) and a process profile.
with grist as (
    select g.style, sum(g.pct) as total_pct,
           count(*) filter (where f.fermentable is null) as unknown_fermentables,
           count(*) filter (where g.pct > f.max_pct) as over_max
    from {{ ref('style_grists') }} g
    left join {{ ref('fermentables') }} f using (fermentable)
    group by 1
)
select s.style, g.total_pct, g.unknown_fermentables, g.over_max, p.style is null as missing_profile
from {{ ref('stg_styles') }} s
left join grist g using (style)
left join {{ ref('style_profiles') }} p using (style)
where g.style is null or abs(g.total_pct - 100) > 0.01 or g.unknown_fermentables > 0 or g.over_max > 0
   or p.style is null
