-- One row per in-scope vehicle recall campaign, vehicle and part class. Day 3 uses
-- report_received_date as "the day the recall started" in the backtest.

with campaigns as (
    select
        campaign_number,
        min(report_received_date)           as report_received_date,
        min(owner_notification_date)        as owner_notification_date,
        max(potentially_affected)           as potentially_affected,
        any_value(manufacturer)             as manufacturer,
        any_value(initiated_by)             as initiated_by,
        bool_or(do_not_drive)               as do_not_drive
    from {{ ref('stg_recalls') }}
    group by campaign_number
)

select distinct
    rc.campaign_number,
    rc.make,
    rc.model,
    rc.model_year,
    rc.part_class,
    c.report_received_date,
    c.owner_notification_date,
    c.potentially_affected,
    c.manufacturer,
    c.initiated_by,
    c.do_not_drive
from {{ ref('int_recall_components') }} as rc
join campaigns as c using (campaign_number)
