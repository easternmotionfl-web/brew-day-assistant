-- Published style ranges from every style guide we have, one row per (source, guide style).
-- BA: public, committed. BJCP: local only (header-only stand-in in the public repo).
select
    'BA'                                as source,
    {{ var('ba_guide_year') }}          as guide_year,
    guide_style                         as guide_style_id,
    guide_style,
    cast(null as varchar)               as bjcp_code,
    og_low, og_high, fg_low, fg_high, abv_low, abv_high, ibu_low, ibu_high, srm_low, srm_high,
    cast(null as varchar)               as tags,
    cast(null as varchar)               as url
from {{ ref('style_guide_ba') }}
union all
select
    'BJCP',
    {{ var('bjcp_guide_year') }},
    guide_style_id,
    guide_style,
    bjcp_code,
    og_low, og_high, fg_low, fg_high, abv_low, abv_high, ibu_low, ibu_high, srm_low, srm_high,
    tags,
    url
from {{ ref('style_guide_bjcp') }}
