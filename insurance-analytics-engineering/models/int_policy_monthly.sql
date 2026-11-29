-- int_policy_monthly: policy-month rollup of premiums due and paid.
-- Incremental: the runner replaces {{ watermark }} with the newest
-- premium_month already loaded, so a re-run processes 0 new months.
-- Only premiums for known policies, with a non-negative amount, and due
-- on or before the policy's status date (no premiums after a lapse) count.
select p.policy_id as policy_id,
       substr(p.due_date, 1, 7) as premium_month,
       count(*) as premiums_due,
       sum(case when p.status = 'paid' then 1 else 0 end) as premiums_paid,
       sum(p.amount) as amount_due,
       sum(case when p.status = 'paid' then p.amount else 0 end) as amount_paid
from {{ ref('stg_premiums') }} p
join {{ ref('stg_policies') }} pol on pol.policy_id = p.policy_id
where p.policy_id is not null
  and p.amount >= 0
  and substr(p.due_date, 1, 7) > '{{ watermark }}'
  and (pol.status in ('in_force', 'claim_paid') or p.due_date <= pol.status_date)
group by p.policy_id, substr(p.due_date, 1, 7)
