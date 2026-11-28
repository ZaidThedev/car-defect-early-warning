-- Staging must keep every raw recall row.
select raw_rows, staged_rows
from (select count(*) as raw_rows from {{ source('raw', 'recalls') }}),
     (select count(*) as staged_rows from {{ ref('stg_recalls') }})
where raw_rows <> staged_rows
