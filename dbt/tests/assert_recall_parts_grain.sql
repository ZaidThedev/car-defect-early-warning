-- fct_recall_parts has one row per campaign, vehicle and part class (null counts as a value).
select campaign_number, make, model, model_year, part_class, count(*) as n
from {{ ref('fct_recall_parts') }}
group by all
having count(*) > 1
