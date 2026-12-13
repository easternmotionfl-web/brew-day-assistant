-- Hops you've used together, and how those beers scored. Python mirror: recommend.hop_pairings.
with hop_batches as (
    select distinct batch_id, hop from {{ ref('stg_batch_hops') }}
),

pairs as (
    select a.batch_id, a.hop as hop_a, b.hop as hop_b
    from hop_batches a
    join hop_batches b on a.batch_id = b.batch_id and a.hop < b.hop
)

select
    p.hop_a,
    p.hop_b,
    count(*)                                   as batches_together,
    count(f.avg_overall)                       as rated_batches,
    round(avg(f.avg_overall), 2)               as avg_overall,
    arg_max(f.batch_name, f.avg_overall)       as best_batch,
    coalesce(list_contains(string_split(replace(va.pairings, '; ', ';'), ';'), p.hop_b)
          or list_contains(string_split(replace(vb.pairings, '; ', ';'), ';'), p.hop_a), false) as is_listed_pairing
from pairs p
join {{ ref('fct_batches') }} f using (batch_id)
left join {{ ref('stg_hop_varieties') }} va on va.hop = p.hop_a
left join {{ ref('stg_hop_varieties') }} vb on vb.hop = p.hop_b
group by p.hop_a, p.hop_b, va.pairings, vb.pairings
order by avg_overall desc nulls last, batches_together desc
