-- One row per complaint and component, as in the raw file, with clean types.
-- Blanks become null. Values that cannot be real become null, with a flag saying so.

with source as (
    select * from {{ source('raw', 'complaints') }}
),

typed as (
    select
        {{ to_int('cmplid') }}                          as complaint_row_id,
        {{ clean_text('odino') }}                       as odino,
        {{ clean_text('mfr_name') }}                    as manufacturer,
        upper({{ clean_text('maketxt') }})              as make,
        upper({{ clean_text('modeltxt') }})             as model,
        {{ to_int('yeartxt') }}                         as model_year_raw,
        {{ clean_text('prod_type') }}                   as product_type,
        {{ clean_text('compdesc') }}                    as component_description,
        -- 'STEERING:COLUMN' -> 'STEERING'. The part before the first colon is what we map.
        trim(split_part({{ clean_text('compdesc') }}, ':', 1)) as component,
        {{ yes_no('crash') }}                           as crash,
        {{ yes_no('fire') }}                            as fire,
        {{ to_int('injured') }}                         as injured,
        {{ to_int('deaths') }}                          as deaths,
        {{ to_int('miles') }}                           as miles,
        {{ to_int('veh_speed') }}                       as vehicle_speed,
        {{ clean_text('state') }}                       as state,
        {{ clean_text('cmpl_type') }}                   as complaint_source,
        {{ parse_date('ldate') }}                       as received_date,
        {{ parse_date('datea') }}                       as added_date,
        {{ parse_date('faildate') }}                    as incident_date_raw,
        {{ clean_text('cdescr') }}                      as complaint_text,
        source_file
    from source
)

select
    * exclude (model_year_raw, incident_date_raw),
    -- 9999 means unknown.
    case when model_year_raw between 1900 and 2100 then model_year_raw end as model_year,
    -- 1901-01-01 is a placeholder. A date before 1950 or after the complaint was added
    -- cannot be the real incident date.
    case
        when incident_date_raw >= date '1950-01-01' and incident_date_raw <= added_date
            then incident_date_raw
    end                                                 as incident_date,
    incident_date_raw is not null
        and not (incident_date_raw >= date '1950-01-01' and incident_date_raw <= added_date)
                                                        as is_incident_date_invalid
from typed
