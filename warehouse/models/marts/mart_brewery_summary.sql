-- One row: the Home screen's headline numbers (same as brewday.summary.brewery_summary).
select
    count(*)                                         as beers_brewed,
    count(avg_overall)                               as beers_rated,
    round(avg(avg_overall), 2)                       as average_rating
from {{ ref('fct_batches') }}
