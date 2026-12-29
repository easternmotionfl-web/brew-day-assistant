-- Each person rates a beer once (same rule as brewday.ratings.save_rating; names compared case-insensitively).
select batch_id, lower(trim(taster)) as taster, count(*) as ratings
from {{ ref('stg_tastings') }}
group by 1, 2
having count(*) > 1
