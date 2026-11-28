-- One row per in-scope complaint (ODINO). This is the unit to count, never raw rows.

with complaint_rows as (
    select * from {{ ref('stg_complaints') }}
    where product_type = 'V'
      and model_year between {{ var('min_model_year') }} and {{ var('max_model_year') }}
),

parts as (
    select
        odino,
        -- coalesce: a complaint with no known part gets an empty list, not null
        coalesce(list_sort(list(distinct part_class) filter (where part_class is not null)), [])
                                                                                 as part_classes,
        bool_or(is_unknown_component)                                            as has_unknown_component
    from {{ ref('int_complaint_components') }}
    group by odino
)

select
    c.odino,
    -- These are the same on every row of a complaint, so any_value is safe.
    -- The unique test on odino would fail if a complaint had two vehicles.
    any_value(c.received_date)          as received_date,
    any_value(c.added_date)             as added_date,
    any_value(c.incident_date)          as incident_date,
    any_value(c.make)                   as make,
    any_value(c.model)                  as model,
    any_value(c.model_year)             as model_year,
    any_value(c.manufacturer)           as manufacturer,
    bool_or(c.crash)                    as crash,
    bool_or(c.fire)                     as fire,
    max(c.injured)                      as injured,
    max(c.deaths)                       as deaths,
    max(c.miles)                        as miles,
    max(c.vehicle_speed)                as vehicle_speed,
    any_value(c.state)                  as state,
    any_value(c.complaint_source)       as complaint_source,
    any_value(c.complaint_text)         as complaint_text,
    coalesce(any_value(p.part_classes), [])      as part_classes,
    coalesce(len(any_value(p.part_classes)) > 0, false) as has_known_part,
    any_value(p.has_unknown_component)  as has_unknown_component,
    count(*)                            as component_count
from complaint_rows as c
left join parts as p using (odino)
group by c.odino
