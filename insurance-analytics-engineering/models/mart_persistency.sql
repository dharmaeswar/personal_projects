-- mart_persistency: persistency by product and issue year.
select product as product,
       substr(issue_date, 1, 4) as issue_year,
       count(*) as policies_issued,
       sum(case when status = 'in_force' then 1 else 0 end) as policies_in_force,
       cast(sum(case when status = 'in_force' then 1 else 0 end) as real) / count(*) as persistency_rate,
       sum(annual_premium) as annual_premium_issued,
       sum(case when status = 'in_force' then annual_premium else 0 end) as annual_premium_in_force
from {{ ref('stg_policies') }}
group by product, substr(issue_date, 1, 4)
