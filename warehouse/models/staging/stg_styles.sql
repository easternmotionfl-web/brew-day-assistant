select
    trim(style)        as style,
    style_family
from {{ ref('styles') }}
