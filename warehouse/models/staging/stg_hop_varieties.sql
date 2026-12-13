select
    trim(hop)                                  as hop,
    origin,
    lower(purpose)                             as purpose,
    alpha_low_pct,
    alpha_high_pct,
    round((alpha_low_pct + alpha_high_pct) / 2, 2) as alpha_typical_pct,
    flavor_families,
    aroma_notes,
    recommended_styles,
    also_try_styles
from {{ ref('hop_varieties') }}
