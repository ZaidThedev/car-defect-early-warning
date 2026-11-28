-- In-scope vehicle recalls, one row per campaign, vehicle and component, with the part
-- class. Recall component names are mostly the same as in complaints, so the same
-- mapping is used. part_class is null when a name is not in the mapping.

select distinct
    r.campaign_number,
    r.make,
    r.model,
    r.model_year,
    r.component,
    m.part_class,
    m.component is not null             as is_in_mapping
from {{ ref('stg_recalls') }} as r
left join {{ ref('component_to_class') }} as m
    on r.component = m.component
where r.recall_type = 'V'
  and r.model_year between {{ var('min_model_year') }} and {{ var('max_model_year') }}
