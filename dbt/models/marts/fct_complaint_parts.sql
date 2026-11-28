-- One row per in-scope complaint and known part class. Day 3 counts these per
-- make x model x model year x part, by the date NHTSA received the complaint.

select distinct
    cc.odino,
    cc.part_class,
    f.make,
    f.model,
    f.model_year,
    f.received_date
from {{ ref('int_complaint_components') }} as cc
join {{ ref('fct_complaints') }} as f using (odino)
where cc.part_class is not null
