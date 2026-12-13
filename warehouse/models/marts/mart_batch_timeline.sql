-- Fermentation timeline: one row per batch per logged day, numbered from brew day (day 0),
-- with the gravity reading, attenuation so far and the drop since the previous reading.
select
    d.batch_id,
    b.batch_name,
    d.log_date,
    date_diff('day', b.brew_date, d.log_date)               as day_number,
    d.entry_count,
    d.entries,
    d.gravity,
    case when d.gravity is not null and b.actual_og is not null
         then {{ apparent_attenuation_pct('b.actual_og', 'd.gravity') }} end as attenuation_so_far_pct,
    d.points_dropped,
    d.is_stable,
    d.has_dry_hop,
    d.has_addition
from {{ ref('int_batch_log_days') }} d
join {{ ref('stg_batches') }} b using (batch_id)
