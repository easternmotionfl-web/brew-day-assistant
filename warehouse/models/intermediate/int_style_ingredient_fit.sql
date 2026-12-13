-- Which yeasts and hops are matched to each style in the reference tables.
-- fit_type: 'traditional' (recommended_styles, published convention) or
--           'experimental' (also_try_styles, your own crossover ideas).
with listed as (
    select 'yeast' as ingredient_type, yeast as ingredient, recommended_styles, also_try_styles
    from {{ ref('stg_yeasts') }}
    union all
    select 'hop', hop, recommended_styles, also_try_styles
    from {{ ref('stg_hop_varieties') }}
),

traditional as (
    select ingredient_type, ingredient,
           trim(unnest(string_split(recommended_styles, ';'))) as style
    from listed
),

experimental as (
    select ingredient_type, ingredient,
           trim(unnest(string_split(coalesce(also_try_styles, ''), ';'))) as style
    from listed
)

select style, ingredient_type, ingredient, 'traditional' as fit_type
from traditional
union all
select e.style, e.ingredient_type, e.ingredient, 'experimental'
from experimental e
where e.style <> ''
  and not exists (
      select 1 from traditional t
      where t.style = e.style and t.ingredient_type = e.ingredient_type and t.ingredient = e.ingredient)
