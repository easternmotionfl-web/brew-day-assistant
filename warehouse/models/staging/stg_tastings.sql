select
    tasting_id,
    batch_id,
    taster,
    cast(aroma as double)            as aroma,
    cast(flavor as double)           as flavor,
    cast(mouthfeel as double)        as mouthfeel,
    cast(overall as double)          as overall,
    cast(would_brew_again as boolean) as would_brew_again,
    notes
from {{ ref('tastings') }}
