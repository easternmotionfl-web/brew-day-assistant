select
    batch_id,
    hop,
    cast(oz as double)        as oz,
    cast(alpha_pct as double) as alpha_pct,
    hop_use,
    -- boil/whirlpool: minutes; dry_hop: day of fermentation
    cast(minutes as double)   as minutes
from {{ ref('batch_hops') }}
