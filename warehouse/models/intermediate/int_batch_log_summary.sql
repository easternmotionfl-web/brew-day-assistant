-- One row per batch with a fermentation log: latest reading and whether gravity has settled.
select
    batch_id,
    count(*)                                                as log_days,
    sum(entry_count)                                        as log_entries,
    max(case when is_latest_reading then gravity end)       as latest_gravity,
    max(case when is_latest_reading then log_date end)      as latest_gravity_date,
    bool_or(case when is_latest_reading then is_stable end) as gravity_stable,
    min(case when has_dry_hop then log_date end)            as first_dry_hop_date
from {{ ref('int_batch_log_days') }}
group by 1
