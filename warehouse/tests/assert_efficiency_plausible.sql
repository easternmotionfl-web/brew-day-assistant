-- Efficiency outside 40-95% usually means a typo in OG, volume or the grain bill.
select batch_id, actual_efficiency_pct
from {{ ref('fct_batches') }}
where actual_efficiency_pct not between 40 and 95
