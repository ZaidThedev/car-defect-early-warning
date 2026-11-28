-- One row per recall campaign, vehicle and component, with clean types.

with source as (
    select * from {{ source('raw', 'recalls') }}
),

typed as (
    select
        {{ to_int('record_id') }}                       as recall_row_id,
        {{ clean_text('campno') }}                      as campaign_number,
        upper({{ clean_text('maketxt') }})              as make,
        upper({{ clean_text('modeltxt') }})             as model,
        {{ to_int('yeartxt') }}                         as model_year_raw,
        {{ clean_text('compname') }}                    as component_description,
        trim(split_part({{ clean_text('compname') }}, ':', 1)) as component,
        {{ clean_text('mfgname') }}                     as manufacturer,
        {{ clean_text('rcltypecd') }}                   as recall_type,
        {{ to_int('potaff') }}                          as potentially_affected,
        {{ clean_text('influenced_by') }}               as initiated_by,
        {{ parse_date('rcdate') }}                      as report_received_date,
        {{ parse_date('odate') }}                       as owner_notification_date_raw,
        {{ parse_date('datea') }}                       as added_date,
        {{ clean_text('desc_defect') }}                 as defect_summary,
        {{ clean_text('conequence_defect') }}           as consequence_summary,
        {{ clean_text('corrective_action') }}           as corrective_action,
        upper({{ clean_text('do_not_drive') }}) = 'YES' as do_not_drive,
        upper({{ clean_text('park_outside') }}) = 'YES' as park_outside,
        source_file
    from source
)

select
    * exclude (model_year_raw, owner_notification_date_raw),
    case when model_year_raw between 1900 and 2100 then model_year_raw end as model_year,
    -- 11111111 and 19010101 are placeholders. Future dates can be planned notifications.
    case
        when owner_notification_date_raw >= date '1950-01-01' then owner_notification_date_raw
    end                                                 as owner_notification_date
from typed
