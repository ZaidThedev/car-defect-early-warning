-- fct_complaint_parts has one row per complaint and part class.
select odino, part_class, count(*) as n
from {{ ref('fct_complaint_parts') }}
group by all
having count(*) > 1
