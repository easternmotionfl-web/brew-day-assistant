-- Reference specs must have low <= high and sane bounds.
select 'yeast' as kind, yeast as name
from {{ ref('stg_yeasts') }}
where attenuation_low_pct > attenuation_high_pct
   or temp_low_f > temp_high_f
   or attenuation_low_pct not between 40 and 105
union all
select 'hop', hop
from {{ ref('stg_hop_varieties') }}
where alpha_low_pct > alpha_high_pct
   or alpha_low_pct not between 0 and 25
   or beta_low_pct > beta_high_pct
   or oil_low_ml > oil_high_ml
   or alpha_retained_6mo_pct not between 1 and 100
