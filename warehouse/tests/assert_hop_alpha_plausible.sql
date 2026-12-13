{{ config(severity='warn') }}
-- A logged alpha more than 2 points outside the variety's published range is likely a typo
-- (or a hop mislabeled in the log). Warns, doesn't fail.
select a.batch_id, a.hop, a.alpha_pct, a.alpha_low_pct, a.alpha_high_pct
from {{ ref('int_batch_hop_additions') }} a
where not a.alpha_is_estimated
  and a.has_reference
  and (a.alpha_pct < a.alpha_low_pct - 2 or a.alpha_pct > a.alpha_high_pct + 2)
