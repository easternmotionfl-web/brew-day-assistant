-- One row per (style, yeast or hop) that is either matched to the style in the reference data
-- or that you've actually brewed in that style. The base layer for recipe ideas.
--
-- fit_source
--   traditional             on the published list, not yet brewed by you in this style
--   traditional_and_proven  on the published list and you've brewed it in this style
--   proven_off_list         not on the list (or only an also_try idea), but you've brewed it in this style
--   experimental            your also_try_styles idea, not brewed yet
--
-- suggestion_tier (same rules as reference.style_pairings in Python)
--   1 proven      brewed in this style, avg score >= 4.0
--   2 traditional on the published list, not proven
--   3 explore     experimental idea, or brewed off-list with avg 3.5-4.0 or not yet rated
--   4 skip        brewed off-list and scored below 3.5
with batches as (
    select batch_id, style, yeast, avg_overall, brew_date from {{ ref('fct_batches') }}
),

used_in_style as (
    select style, 'yeast' as ingredient_type, yeast as ingredient, batch_id from batches
    union
    select b.style, 'hop', h.hop, b.batch_id
    from {{ ref('stg_batch_hops') }} h
    join batches b using (batch_id)
),

in_style as (
    select
        u.style, u.ingredient_type, u.ingredient,
        count(distinct u.batch_id)        as your_batches_in_style,
        round(avg(b.avg_overall), 2)      as your_avg_in_style,
        max(b.brew_date)                  as last_used_in_style
    from used_in_style u
    join batches b using (batch_id)
    group by 1, 2, 3
),

overall as (
    select
        u.ingredient_type, u.ingredient,
        count(distinct u.batch_id)        as your_batches_with_ingredient,
        round(avg(b.avg_overall), 2)      as your_avg_with_ingredient
    from used_in_style u
    join batches b using (batch_id)
    group by 1, 2
),

style_history as (
    select style, count(*) as your_batches_of_style, round(avg(avg_overall), 2) as your_style_avg_overall
    from batches
    group by 1
),

candidates as (
    select style, ingredient_type, ingredient from {{ ref('int_style_ingredient_fit') }}
    union
    select style, ingredient_type, ingredient from in_style
),

classified as (
    select
        c.style,
        c.ingredient_type,
        c.ingredient,
        bool_or(f.fit_type = 'traditional')  over w as is_traditional,
        bool_or(f.fit_type = 'experimental') over w as is_experimental,
        i.your_batches_in_style,
        i.your_avg_in_style,
        i.last_used_in_style
    from candidates c
    left join {{ ref('int_style_ingredient_fit') }} f using (style, ingredient_type, ingredient)
    left join in_style i using (style, ingredient_type, ingredient)
    window w as (partition by c.style, c.ingredient_type, c.ingredient)
)

select distinct
    c.style,
    s.style_family,
    c.ingredient_type,
    c.ingredient,
    case
        when coalesce(c.is_traditional, false) and c.your_batches_in_style is not null then 'traditional_and_proven'
        when coalesce(c.is_traditional, false) then 'traditional'
        when c.your_batches_in_style is not null then 'proven_off_list'
        else 'experimental'
    end                                                as fit_source,
    {{ suggestion_tier('coalesce(c.is_traditional, false)', 'c.your_batches_in_style is not null',
                       'c.your_avg_in_style') }}       as suggestion_tier,
    coalesce(c.your_batches_in_style, 0)               as your_batches_in_style,
    c.your_avg_in_style,
    c.last_used_in_style,
    coalesce(o.your_batches_with_ingredient, 0)        as your_batches_with_ingredient,
    o.your_avg_with_ingredient,
    coalesce(sh.your_batches_of_style, 0)              as your_batches_of_style,
    sh.your_style_avg_overall
from classified c
left join {{ ref('stg_styles') }} s using (style)
left join overall o using (ingredient_type, ingredient)
left join style_history sh using (style)
order by c.style, c.ingredient_type desc, suggestion_tier, c.your_avg_in_style desc nulls last,
         o.your_avg_with_ingredient desc nulls last, c.ingredient
