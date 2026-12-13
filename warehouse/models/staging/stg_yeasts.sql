select
    trim(yeast)                         as yeast,
    lab,
    product_code,
    lower(form)                         as form,
    yeast_family,
    attenuation_low_pct,
    attenuation_high_pct,
    temp_low_f,
    temp_high_f,
    lower(flocculation)                 as flocculation,
    alcohol_tolerance_pct,
    recommended_styles,
    also_try_styles
from {{ ref('yeasts') }}
