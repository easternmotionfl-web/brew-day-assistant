select
    batch_id,
    count(*)                                            as tasting_count,
    round(avg(aroma), 2)                                as avg_aroma,
    round(avg(flavor), 2)                               as avg_flavor,
    round(avg(mouthfeel), 2)                            as avg_mouthfeel,
    round(avg(overall), 2)                              as avg_overall,
    round(avg(case when would_brew_again then 1.0 else 0.0 end), 2) as brew_again_rate,
    string_agg(notes, ' | ')                            as tasting_notes
from {{ ref('stg_tastings') }}
group by 1
