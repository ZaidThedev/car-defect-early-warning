-- Every complaint gets at least one predicted class, and only classes from the seed.
{{ config(tags=['needs_predictions']) }}

with predicted as (
    select odino, unnest(predicted_part_classes) as part_class
    from {{ ref('fct_complaint_predictions') }}
)
select odino, 'unknown class ' || part_class as problem
from predicted
where part_class not in (select part_class from {{ ref('component_to_class') }} where part_class is not null)
union all
select odino, 'no class predicted'
from {{ ref('fct_complaint_predictions') }}
where len(predicted_part_classes) = 0
