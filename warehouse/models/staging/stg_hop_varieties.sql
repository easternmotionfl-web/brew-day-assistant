-- One row per hop: our curated varieties (seeds_reference/hop_varieties.csv) merged with the published specs
-- (seeds_reference/hop_specs.csv, ~220 hops). Curated values win where both exist; specs fill the rest.
-- Python mirror: reference.load_hop_varieties.
with curated as (
    select *, coalesce(nullif(trim(spec_name), ''), trim(hop)) as spec_key
    from {{ ref('hop_varieties') }}
),

specs as (
    select * from {{ ref('hop_specs') }}
),

merged as (
    select
        coalesce(trim(c.hop), trim(s.hop))                       as hop,
        c.hop is not null                                       as is_curated,
        s.hop                                                   as spec_name,
        coalesce(s.country, c.origin)                           as country,
        c.origin,
        lower(c.purpose)                                        as purpose,
        s.chem_purpose,
        -- typical alpha: curated range when we have one (used to fill blank alphas), else published range
        coalesce(c.alpha_low_pct, s.alpha_low_pct)              as alpha_low_pct,
        coalesce(c.alpha_high_pct, s.alpha_high_pct)            as alpha_high_pct,
        s.alpha_low_pct                                         as published_alpha_low_pct,
        s.alpha_high_pct                                        as published_alpha_high_pct,
        s.beta_low_pct, s.beta_high_pct,
        s.oil_low_ml, s.oil_high_ml,
        s.cohumulone_low_pct, s.cohumulone_high_pct,
        s.aroma_citrus, s.aroma_tropical, s.aroma_stone_fruit, s.aroma_berry, s.aroma_floral,
        s.aroma_grassy, s.aroma_herbal, s.aroma_spice, s.aroma_resin_pine,
        s.aroma_tags,
        coalesce(nullif(c.flavor_families, ''), nullif(concat_ws(';',
            case when s.aroma_citrus >= 3 then 'citrus' end,
            case when s.aroma_tropical >= 3 then 'tropical' end,
            case when s.aroma_stone_fruit >= 3 then 'stone_fruit' end,
            case when s.aroma_berry >= 3 then 'berry' end,
            case when s.aroma_floral >= 3 then 'floral' end,
            case when s.aroma_grassy >= 3 then 'grassy' end,
            case when s.aroma_herbal >= 3 then 'herbal' end,
            case when s.aroma_spice >= 3 then 'spicy' end,
            case when s.aroma_resin_pine >= 3 then 'pine' end), ''))                as flavor_families,
        coalesce(nullif(c.aroma_notes, ''), replace(s.aroma_tags, ';', ', '))   as aroma_notes,
        c.recommended_styles,
        c.also_try_styles,
        coalesce(nullif(c.substitutes, ''), nullif(s.wallbrew_substitutes, '')) as substitutes,
        case when nullif(c.substitutes, '') is not null then 'curated'
             when nullif(s.wallbrew_substitutes, '') is not null then 'Wall Brew' end as substitutes_source,
        nullif(c.pairings, '')                                  as pairings,
        nullif(c.lineage, '')                                   as lineage,
        nullif(c.profile, '')                                   as profile,
        nullif(c.usage_details, '')                             as usage_details,
        c.alpha_retained_6mo_pct,
        nullif(c.storage_note, '')                              as storage_note,
        s.spec_sources,
        s.source_url,
        nullif(c.curation_sources, '')                          as curation_sources
    from curated c
    full outer join specs s on s.hop = c.spec_key
)

select
    *,
    round((alpha_low_pct + alpha_high_pct) / 2, 2) as alpha_typical_pct
from merged
