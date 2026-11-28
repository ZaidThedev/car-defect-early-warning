-- In-scope complaints only (vehicles, model years 2015+), one row per complaint and
-- component, with the part class from the mapping seed. part_class is null for
-- components we leave out on purpose (unknown, equipment, ...).

select distinct
    c.odino,
    c.component,
    m.part_class,
    coalesce(m.note, '') = 'Unknown'    as is_unknown_component,
    m.component is not null             as is_in_mapping
from {{ ref('stg_complaints') }} as c
left join {{ ref('component_to_class') }} as m
    on c.component = m.component
where c.product_type = 'V'
  and c.model_year between {{ var('min_model_year') }} and {{ var('max_model_year') }}
