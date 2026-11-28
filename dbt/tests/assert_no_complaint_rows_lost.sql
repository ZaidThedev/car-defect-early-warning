-- Staging must keep every raw complaint row. A returned row means failure.
select raw_rows, staged_rows
from (select count(*) as raw_rows from {{ source('raw', 'complaints') }}),
     (select count(*) as staged_rows from {{ ref('stg_complaints') }})
where raw_rows <> staged_rows
