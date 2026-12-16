-- One row per batch per day that has log entries. Gravity is the day's fermentation reading
-- (the lowest if there were several); readings are compared with the previous reading day.
with entries as (
    select * from {{ ref('stg_batch_log') }}
),

days as (
    select
        batch_id,
        log_date,
        count(*)                                                        as entry_count,
        string_agg(entry_text, '; ' order by coalesce(log_time, ''), type_order, coalesce(item, ''), entry_text) as entries,
        min(case when is_fermentation_reading then gravity end)         as gravity,
        bool_or(entry_type = 'dry_hop')                                 as has_dry_hop,
        bool_or(entry_type = 'addition')                                as has_addition
    from entries
    group by 1, 2
),

readings as (
    select
        batch_id,
        log_date,
        lag(gravity) over (partition by batch_id order by log_date)     as prev_gravity,
        lag(log_date) over (partition by batch_id order by log_date)    as prev_reading_date,
        row_number() over (partition by batch_id order by log_date desc) as reading_rank_desc
    from days
    where gravity is not null
)

select
    d.*,
    r.prev_gravity,
    r.prev_reading_date,
    r.reading_rank_desc = 1                                             as is_latest_reading,
    case when r.prev_gravity is not null
         then round({{ gravity_points('r.prev_gravity') }} - {{ gravity_points('d.gravity') }}, 0) end as points_dropped,
    -- stable = same gravity (to 0.001) as the previous reading, taken on an earlier day
    case when d.gravity is null or r.prev_gravity is null then null
         else abs(d.gravity - r.prev_gravity) < 0.0005 end              as is_stable
from days d
left join readings r using (batch_id, log_date)
