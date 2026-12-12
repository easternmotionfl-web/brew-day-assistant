-- Tasting scores are on a 1-5 scale.
select tasting_id
from {{ ref('fct_tastings') }}
where least(aroma, flavor, mouthfeel, overall) < 1
   or greatest(aroma, flavor, mouthfeel, overall) > 5
