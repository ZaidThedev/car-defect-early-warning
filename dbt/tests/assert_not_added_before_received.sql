-- In marts, no complaint is added to the file before NHTSA received it. (Older,
-- out-of-scope complaints do have this problem, so the test checks the marts only.)
select odino, received_date, added_date
from {{ ref('fct_complaints') }}
where added_date < received_date
