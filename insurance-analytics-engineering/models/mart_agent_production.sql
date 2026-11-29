-- mart_agent_production: agent production with premium in force.
select a.agent_id as agent_id,
       a.agent_name as agent_name,
       a.region as region,
       count(pol.policy_id) as policies_sold,
       sum(pol.annual_premium) as annual_premium_sold,
       sum(case when pol.status = 'in_force' then pol.annual_premium else 0 end) as premium_in_force,
       cast(sum(case when pol.status = 'in_force' then 1 else 0 end) as real) / count(pol.policy_id) as persistency_rate
from {{ ref('stg_policies') }} pol
join {{ source('raw', 'agents') }} a on a.agent_id = pol.agent_id
group by a.agent_id, a.agent_name, a.region
