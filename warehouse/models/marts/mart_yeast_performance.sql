-- How each yeast strain performs for you: attenuation vs. spec, and how the beers scored.
select
    f.yeast,
    any_value(f.yeast_lab)                         as lab,
    any_value(f.yeast_family)                      as yeast_family,
    count(*)                                       as batches,
    count(f.avg_overall)                           as rated_batches,
    round(avg(f.avg_overall), 2)                   as avg_overall,
    round(avg(f.apparent_attenuation_pct), 1)      as avg_attenuation_pct,
    any_value(f.yeast_attenuation_low_pct)         as spec_attenuation_low_pct,
    any_value(f.yeast_attenuation_high_pct)        as spec_attenuation_high_pct,
    count(*) filter (where f.attenuation_status = 'below')  as batches_below_spec,
    count(*) filter (where f.attenuation_status = 'within') as batches_within_spec,
    count(*) filter (where f.attenuation_status = 'above')  as batches_above_spec,
    arg_max(f.batch_name, f.avg_overall)           as best_batch,
    max(f.brew_date)                               as last_used
from {{ ref('fct_batches') }} f
group by 1
order by avg_overall desc nulls last
