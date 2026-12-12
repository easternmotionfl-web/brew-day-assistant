select
    batch_id,
    count(distinct hop)                                          as hop_varieties,
    sum(oz)                                                      as total_hop_oz,
    sum(case when hop_use = 'boil' then oz else 0 end)           as boil_hop_oz,
    sum(case when hop_use in ('whirlpool', 'dry_hop') then oz else 0 end) as aroma_hop_oz,
    sum(case when hop_use = 'dry_hop' then oz else 0 end)        as dry_hop_oz,
    arg_max(hop, oz)                                             as primary_hop,
    string_agg(distinct hop, ', ' order by hop)                  as hop_list
from {{ ref('stg_batch_hops') }}
group by 1
