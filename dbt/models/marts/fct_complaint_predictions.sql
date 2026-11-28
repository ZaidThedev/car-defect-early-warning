-- One row per in-scope complaint: NHTSA's part classes next to the baseline model's.
-- Built after src/tag_complaints.py has written the predictions (tag: needs_predictions).
{{ config(tags=['needs_predictions']) }}

select
    c.odino,
    c.part_classes                     as nhtsa_part_classes,
    c.has_known_part,
    p.predicted_part_classes,
    -- Only meaningful when NHTSA named a known part. Agreement, not "correct" (ADR 0001).
    case when c.has_known_part
         then list_sort(p.predicted_part_classes) = c.part_classes end as agrees_with_nhtsa,
    p.model_version
from {{ ref('fct_complaints') }} as c
left join {{ source('ml', 'baseline_predictions') }} as p using (odino)
