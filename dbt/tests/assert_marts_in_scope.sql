-- Marts only hold vehicles with model years in scope.
select 'fct_complaints' as model_name, odino as id, model_year
from {{ ref('fct_complaints') }}
where model_year not between {{ var('min_model_year') }} and {{ var('max_model_year') }}
union all
select 'fct_recall_parts', campaign_number, model_year
from {{ ref('fct_recall_parts') }}
where model_year not between {{ var('min_model_year') }} and {{ var('max_model_year') }}
