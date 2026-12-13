-- One row per hop addition, enriched with the variety's reference specs.
-- A blank alpha_pct in your log falls back to the variety's typical (mid-range) alpha,
-- flagged with alpha_is_estimated. Boil additions get Tinseth IBUs at the batch's
-- measured OG and fermenter volume (same formula as calcs.ibu_tinseth); null until both are logged.
select
    h.batch_id,
    h.hop,
    h.oz,
    h.hop_use,
    h.minutes,
    coalesce(h.alpha_pct, v.alpha_typical_pct)        as alpha_pct,
    h.alpha_pct is null                               as alpha_is_estimated,
    v.hop is not null                                 as has_reference,
    v.origin,
    v.purpose,
    v.alpha_low_pct,
    v.alpha_high_pct,
    v.flavor_families,
    case
    when b.actual_og is null or coalesce(b.volume_into_fermenter_gal, 0) = 0 then null
    when h.hop_use = 'boil' then
        {{ ibu_tinseth('coalesce(h.alpha_pct, v.alpha_typical_pct)', 'h.oz', 'h.minutes',
                       'b.volume_into_fermenter_gal', 'b.actual_og') }}
    else 0 end                                        as estimated_ibu
from {{ ref('stg_batch_hops') }} h
join {{ ref('stg_batches') }} b using (batch_id)
left join {{ ref('stg_hop_varieties') }} v using (hop)
