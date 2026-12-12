select
    batch_id,
    fermentable,
    cast(lbs as double)       as lbs,
    cast(ppg as double)       as ppg,
    cast(lovibond as double)  as lovibond,
    cast(is_mashed as boolean) as is_mashed
from {{ ref('batch_fermentables') }}
