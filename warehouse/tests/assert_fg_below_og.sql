-- A batch can't finish higher than it started.
select batch_id, actual_og, actual_fg
from {{ ref('fct_batches') }}
where actual_fg >= actual_og
