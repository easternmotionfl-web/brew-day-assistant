with additions as (
    select * from {{ ref('int_batch_hop_additions') }}
),

flavors as (
    select batch_id, string_agg(distinct flavor, ', ' order by flavor) as hop_flavors
    from (
        select batch_id, unnest(string_split(flavor_families, ';')) as flavor
        from additions
        where flavor_families is not null
    )
    group by 1
)

select
    a.batch_id,
    count(distinct a.hop)                                          as hop_varieties,
    sum(a.oz)                                                      as total_hop_oz,
    sum(case when a.hop_use = 'boil' then a.oz else 0 end)         as boil_hop_oz,
    sum(case when a.hop_use in ('whirlpool', 'dry_hop') then a.oz else 0 end) as aroma_hop_oz,
    sum(case when a.hop_use = 'dry_hop' then a.oz else 0 end)      as dry_hop_oz,
    arg_max(a.hop, a.oz)                                           as primary_hop,
    string_agg(distinct a.hop, ', ' order by a.hop)                as hop_list,
    round(sum(a.estimated_ibu), 1)                                 as estimated_ibu,
    bool_or(a.alpha_is_estimated)                                  as ibu_uses_estimated_alpha,
    any_value(f.hop_flavors)                                       as hop_flavors
from additions a
left join flavors f using (batch_id)
group by 1
