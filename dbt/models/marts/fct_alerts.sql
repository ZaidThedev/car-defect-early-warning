-- One row per alert episode: the first week a detector fired for a make x model x model year
-- x part group after 13 quiet weeks. Built after src/run_alerts.py (tag: needs_alerts).
{{ config(tags=['needs_alerts']) }}

with alerts as (
    select * from {{ source('ml', 'alerts') }}
),

-- The newest recall of the same group dated after the alert, within 365 days: was the
-- alert followed by a recall? Uses recalls known today, so it is for reading the alerts,
-- not for scoring the detector (that is src/backtest.py).
next_recall as (
    select
        a.detector, a.make, a.model, a.model_year, a.part_class, a.week_start,
        min(r.report_received_date) as next_recall_date,
        arg_min(r.campaign_number, r.report_received_date) as next_recall_campaign
    from alerts as a
    join {{ ref('fct_recall_parts') }} as r
      on r.make = a.make and r.model = a.model and r.model_year = a.model_year
     and r.part_class = a.part_class
     and r.report_received_date > a.alert_date
     and r.report_received_date <= a.alert_date + interval 365 day
    group by all
)

select
    a.run_id,
    a.detector,
    a.make,
    a.model,
    a.model_year::integer                    as model_year,
    a.part_class,
    a.week_start,
    a.alert_date,
    a.complaints_week,
    a.complaints_last_4_weeks,
    a.baseline_per_week,
    a.statistic,
    a."limit"                                as alert_limit,
    n.next_recall_campaign,
    n.next_recall_date,
    (n.next_recall_date - a.alert_date)::integer as days_to_recall
from alerts as a
left join next_recall as n using (detector, make, model, model_year, part_class, week_start)
