-- The part_classes list in fct_complaints and the rows of fct_complaint_parts agree.
with from_list as (
    select odino, unnest(part_classes) as part_class from {{ ref('fct_complaints') }}
),
from_table as (
    select odino, part_class from {{ ref('fct_complaint_parts') }}
)
(select * from from_list except select * from from_table)
union all
(select * from from_table except select * from from_list)
