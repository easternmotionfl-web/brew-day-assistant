{{ config(severity='warn') }}
-- A dry hop in the fermentation log should also be in batch_hops (the schedule IBUs and hop marts use).
select l.batch_id, l.log_date, l.item
from {{ ref('stg_batch_log') }} l
left join {{ ref('stg_batch_hops') }} h
  on h.batch_id = l.batch_id and h.hop = l.item and h.hop_use = 'dry_hop'
where l.entry_type = 'dry_hop' and h.batch_id is null
