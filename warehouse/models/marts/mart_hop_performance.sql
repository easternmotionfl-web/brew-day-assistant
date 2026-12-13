-- Which hops show up in your best-rated beers, with each variety's reference profile.
with hop_batches as (
    select distinct h.hop, h.batch_id
    from {{ ref('stg_batch_hops') }} h
)

select
    hb.hop,
    v.country,
    v.purpose,
    v.flavor_families,
    v.alpha_low_pct,
    v.alpha_high_pct,
    v.beta_low_pct,
    v.beta_high_pct,
    v.oil_low_ml,
    v.oil_high_ml,
    v.substitutes,
    count(*)                         as batches,
    count(f.avg_overall)             as rated_batches,
    round(avg(f.avg_overall), 2)     as avg_overall,
    round(avg(f.avg_aroma), 2)       as avg_aroma,
    arg_max(f.batch_name, f.avg_overall) as best_batch
from hop_batches hb
join {{ ref('fct_batches') }} f using (batch_id)
left join {{ ref('stg_hop_varieties') }} v using (hop)
group by all
order by avg_overall desc nulls last
