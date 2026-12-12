-- How each style family performs for you: quality, consistency, and cost.
select
    style_family,
    count(*)                                   as batches,
    count(avg_overall)                         as rated_batches,
    round(avg(avg_overall), 2)                 as avg_overall,
    round(max(avg_overall), 2)                 as best_overall,
    arg_max(batch_name, avg_overall)           as best_batch,
    round(avg(actual_abv), 1)                  as avg_abv,
    round(avg(efficiency_delta_pct), 1)        as avg_efficiency_delta_pct,
    round(avg(cost_per_pint_usd), 2)           as avg_cost_per_pint_usd,
    sum(pints_packaged)                        as total_pints,
    max(brew_date)                             as last_brewed
from {{ ref('fct_batches') }}
group by 1
order by avg_overall desc nulls last
