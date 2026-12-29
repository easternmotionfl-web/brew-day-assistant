-- One row per batch: recipe targets vs. actuals, packaging metrics, and how it tasted.
select
    b.batch_id,
    b.batch_name,
    b.style,
    b.style_family,
    b.brew_date,
    b.keg_date,
    b.keg_date is null                                         as is_in_progress,
    date_diff('day', b.brew_date, b.keg_date)                  as grain_to_glass_days,

    -- gravity and alcohol
    b.target_og,
    b.actual_og,
    b.target_fg,
    b.actual_fg,
    {{ abv('b.target_og', 'b.target_fg') }}                    as target_abv,
    {{ abv('b.actual_og', 'b.actual_fg') }}                    as actual_abv,
    {{ apparent_attenuation_pct('b.actual_og', 'b.actual_fg') }} as apparent_attenuation_pct,
    round({{ gravity_points('b.actual_og') }} - {{ gravity_points('b.target_og') }}, 0) as og_miss_points,

    -- fermentation log (null when the batch has no log entries)
    lg.latest_gravity,
    lg.latest_gravity_date,
    lg.gravity_stable,
    lg.log_days,

    -- brewhouse
    b.mash_temp_f,

    -- yeast: actual attenuation vs. the strain's published range
    b.yeast,
    y.lab                                                      as yeast_lab,
    y.form                                                     as yeast_form,
    y.yeast_family,
    y.attenuation_low_pct                                      as yeast_attenuation_low_pct,
    y.attenuation_high_pct                                     as yeast_attenuation_high_pct,
    {{ attenuation_status(apparent_attenuation_pct('b.actual_og', 'b.actual_fg'),
                          'y.attenuation_low_pct', 'y.attenuation_high_pct') }} as attenuation_status,
    g.base_malt,
    g.grain_lbs,
    g.srm,
    b.target_ibu,
    b.target_efficiency_pct,
    g.actual_efficiency_pct,
    round(g.actual_efficiency_pct - b.target_efficiency_pct, 1) as efficiency_delta_pct,

    -- style guide (educational comparison; BJCP when available locally, else Brewers Association)
    sg.source                                                  as style_guide_source,
    sg.guide_style                                             as style_guide_style,
    coalesce(sg.stats_checked, 0)                              as style_stats_checked,
    coalesce(sg.stats_in_range, 0)                             as style_stats_in_range,
    sg.notes                                                   as style_guide_notes,

    -- hops
    h.primary_hop,
    h.hop_list,
    h.total_hop_oz,
    h.dry_hop_oz,
    h.hop_flavors,
    h.estimated_ibu,
    h.ibu_uses_estimated_alpha,

    -- packaging and cost
    b.batch_size_gal,
    b.volume_packaged_gal,
    {{ keg_pints('b.volume_packaged_gal') }}                   as pints_packaged,
    b.ingredient_cost_usd,
    round(b.ingredient_cost_usd / nullif({{ keg_pints('b.volume_packaged_gal') }}, 0), 2) as cost_per_pint_usd,

    -- feedback
    coalesce(t.tasting_count, 0)                               as tasting_count,
    t.avg_aroma,
    t.avg_flavor,
    t.avg_mouthfeel,
    t.avg_overall,
    t.brewer_avg_overall,
    t.guest_avg_overall,
    coalesce(t.brewer_tasting_count, 0)                        as brewer_tasting_count,
    coalesce(t.guest_tasting_count, 0)                         as guest_tasting_count,
    t.guest_weight,
    t.brew_again_rate,
    t.tasting_notes,
    case when t.avg_overall is not null
         then rank() over (order by t.avg_overall desc nulls last) end as overall_rank
from {{ ref('stg_batches') }} b
left join {{ ref('int_batch_grain_bill') }} g using (batch_id)
left join {{ ref('int_batch_hops_summary') }} h using (batch_id)
left join {{ ref('stg_yeasts') }} y using (yeast)
left join {{ ref('int_batch_style_summary') }} sg using (batch_id)
left join {{ ref('int_batch_tastings_summary') }} t using (batch_id)
left join {{ ref('int_batch_log_summary') }} lg using (batch_id)
