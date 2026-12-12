-- Efficiency and color recalculated from the grain bill and the measured OG.
with bill as (
    select
        batch_id,
        sum(case when is_mashed then lbs * ppg else 0 end)     as mashed_potential_points,
        sum(case when not is_mashed then lbs * ppg else 0 end) as fixed_points,
        sum(case when is_mashed then lbs else 0 end)           as grain_lbs,
        sum(lbs * lovibond)                                    as color_units,
        arg_max(fermentable, lbs)                              as base_malt
    from {{ ref('stg_batch_fermentables') }}
    group by 1
)

select
    b.batch_id,
    bill.base_malt,
    bill.grain_lbs,
    round(100.0 * ({{ gravity_points('b.actual_og') }} * b.volume_into_fermenter_gal - bill.fixed_points)
          / nullif(bill.mashed_potential_points, 0), 1)                as actual_efficiency_pct,
    {{ srm_morey('bill.color_units / b.batch_size_gal') }}             as srm
from {{ ref('stg_batches') }} b
join bill using (batch_id)
