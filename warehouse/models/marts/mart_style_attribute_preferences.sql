-- Your taste profile by style attribute (BJCP tags such as roasty, hoppy, malty, dark-color):
-- how beers carrying each tag scored for you, vs. your overall average. Empty without local BJCP data.
with tagged as (
    select f.batch_id, f.avg_overall, trim(unnest(string_split(t.tags, ';'))) as tag
    from {{ ref('fct_batches') }} f
    join {{ ref('int_style_guide_targets') }} t
      on t.style = f.style and t.source = 'BJCP' and t.tags is not null
),

overall as (
    select avg(avg_overall) as overall_avg from {{ ref('fct_batches') }}
)

select
    tag,
    count(distinct batch_id)                         as batches,
    count(avg_overall)                               as rated_batches,
    round(avg(avg_overall), 2)                       as avg_overall,
    round(avg(avg_overall) - any_value(o.overall_avg), 2) as vs_your_average
from tagged
cross join overall o
where tag <> ''
group by 1
order by avg_overall desc nulls last, batches desc
