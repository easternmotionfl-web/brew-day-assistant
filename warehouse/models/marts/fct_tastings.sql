-- One row per tasting, with batch context for slicing feedback.
select
    t.tasting_id,
    t.batch_id,
    b.batch_name,
    b.style,
    b.style_family,
    b.brew_date,
    t.taster,
    t.rater_type,
    t.aroma,
    t.flavor,
    t.mouthfeel,
    t.overall,
    t.would_brew_again,
    t.notes
from {{ ref('stg_tastings') }} t
join {{ ref('stg_batches') }} b using (batch_id)
