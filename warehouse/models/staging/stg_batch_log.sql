-- Fermentation log: one row per entry, only on days something happened
-- (gravity readings, brew-day volumes, dry hops, additions like coffee, temperature changes, transfers,
-- packaging, notes).
select
    batch_id,
    cast(log_date as date)                                  as log_date,
    nullif(trim(log_time), '')                              as log_time,   -- optional HH:MM, orders same-day entries
    lower(trim(entry_type))                                 as entry_type,
    nullif(trim(item), '')                                  as item,
    cast(amount as double)                                  as amount,
    case lower(trim(entry_type)) when 'dry_hop' then coalesce(nullif(trim(unit), ''), 'oz')
         when 'volume' then coalesce(nullif(trim(unit), ''), 'gal')
         else nullif(trim(unit), '') end                    as unit,
    cast(gravity as double)                                 as gravity,
    cast(temp_f as double)                                  as temp_f,
    nullif(trim(notes), '')                                 as notes,
    -- a gravity reading that tracks fermentation (pre-boil readings are brew-day calibration, not fermentation)
    lower(trim(entry_type)) = 'gravity'
        and coalesce(lower(trim(item)), '') <> 'pre-boil'   as is_fermentation_reading,
    {{ log_type_order('lower(trim(entry_type))') }}         as type_order,
    {{ log_entry_text("lower(trim(entry_type))", "nullif(trim(item), '')", 'cast(amount as double)',
                      "case lower(trim(entry_type)) when 'dry_hop' then coalesce(nullif(trim(unit), ''), 'oz') when 'volume' then coalesce(nullif(trim(unit), ''), 'gal') else nullif(trim(unit), '') end",
                      'cast(gravity as double)', 'cast(temp_f as double)', "nullif(trim(notes), '')") }} as entry_text
from {{ ref('batch_log') }}
