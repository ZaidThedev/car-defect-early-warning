-- One alert per detector, group and week, and every alert is in the audit log as new_episode.
{{ config(tags=['needs_alerts']) }}

select detector, make, model, model_year, part_class, week_start, 'duplicate alert' as problem
from {{ ref('fct_alerts') }}
group by all
having count(*) > 1
union all
select a.detector, a.make, a.model, a.model_year, a.part_class, a.week_start, 'not in audit log'
from {{ ref('fct_alerts') }} as a
anti join {{ source('ml', 'alert_decisions') }} as d
  on d.run_id = a.run_id and d.detector = a.detector and d.make = a.make and d.model = a.model
 and d.model_year = a.model_year and d.part_class = a.part_class
 and d.week_start = a.week_start and d.decision = 'new_episode'
