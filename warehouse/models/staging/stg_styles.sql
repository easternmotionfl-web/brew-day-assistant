select
    trim(style)        as style,
    style_family,
    nullif(trim(ba_style), '')      as ba_style,
    nullif(trim(bjcp_style_id), '') as bjcp_style_id
from {{ ref('styles') }}
