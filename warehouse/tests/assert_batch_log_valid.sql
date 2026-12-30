-- Fermentation log sanity: gravity rows need a plausible gravity, dry hops and additions need an item,
-- package entries go into a keg, bottle or can, and nothing is logged before brew day.
select l.batch_id, l.log_date, l.entry_type, l.item, l.gravity
from {{ ref('stg_batch_log') }} l
join {{ ref('stg_batches') }} b using (batch_id)
where (l.entry_type = 'gravity' and (l.gravity is null or l.gravity not between 0.990 and 1.200))
   or (l.entry_type in ('dry_hop', 'addition') and l.item is null)
   or (l.entry_type = 'temperature' and l.temp_f is null)
   or (l.entry_type = 'volume' and (l.amount is null or l.amount <= 0 or l.item is null))
   or (l.entry_type = 'package' and l.item is not null and lower(l.item) not in ('keg', 'bottle', 'can'))
   or l.log_date < b.brew_date
