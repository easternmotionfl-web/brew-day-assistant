-- One row per batch. avg_overall blends the brewer's and the guests' averages with the guest weight
-- (BREWDAY_GUEST_WEIGHT, 0-1, default 0.25; same rule as brewday.ratings.blend):
--   both rated -> (1 - w) * brewer + w * guest; one side only -> that side's average.
{% set w = env_var('BREWDAY_GUEST_WEIGHT', '0.25') | float %}
{% set w = [[w, 0.0] | max, 1.0] | min %}
with by_batch as (
    select
        batch_id,
        count(*)                                                        as tasting_count,
        count(*) filter (where rater_type = 'brewer')                   as brewer_tasting_count,
        count(*) filter (where rater_type = 'guest')                    as guest_tasting_count,
        round(avg(aroma), 2)                                            as avg_aroma,
        round(avg(flavor), 2)                                           as avg_flavor,
        round(avg(mouthfeel), 2)                                        as avg_mouthfeel,
        avg(overall) filter (where rater_type = 'brewer')               as brewer_overall_raw,
        avg(overall) filter (where rater_type = 'guest')                as guest_overall_raw,
        round(avg(case when would_brew_again then 1.0 else 0.0 end), 2) as brew_again_rate,
        string_agg(notes, ' | ')                                        as tasting_notes
    from {{ ref('stg_tastings') }}
    group by 1
)
select
    batch_id,
    tasting_count,
    brewer_tasting_count,
    guest_tasting_count,
    avg_aroma,
    avg_flavor,
    avg_mouthfeel,
    round(brewer_overall_raw, 2)                                        as brewer_avg_overall,
    round(guest_overall_raw, 2)                                         as guest_avg_overall,
    round(case
        when brewer_overall_raw is not null and guest_overall_raw is not null
            then (1 - {{ w }}) * brewer_overall_raw + {{ w }} * guest_overall_raw
        else coalesce(brewer_overall_raw, guest_overall_raw)
    end, 2)                                                             as avg_overall,
    cast({{ w }} as double)                                             as guest_weight,
    brew_again_rate,
    tasting_notes
from by_batch
