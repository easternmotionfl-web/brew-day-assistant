-- Which hops show up in your best-rated beers.
with hop_batches as (
    select distinct h.hop, h.batch_id
    from {{ ref('stg_batch_hops') }} h
)

select
    hb.hop,
    count(*)                         as batches,
    count(f.avg_overall)             as rated_batches,
    round(avg(f.avg_overall), 2)     as avg_overall,
    round(avg(f.avg_aroma), 2)       as avg_aroma,
    arg_max(f.batch_name, f.avg_overall) as best_batch
from hop_batches hb
join {{ ref('fct_batches') }} f using (batch_id)
group by 1
order by avg_overall desc nulls last
