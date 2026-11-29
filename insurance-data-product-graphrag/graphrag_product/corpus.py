"""Synthetic corpus: governed insurance / retirement data-product documents.

Every document, product, rider, rate and rule below is invented for this
demo. No real Lincoln Financial data, product, rate or customer is used.
Each document carries a source system, an owner, an effective date and a
data contract version, the same provenance a governed data product needs.
"""

DOCS = [
    {
        "doc_id": "annuity-fixed-indexed",
        "title": "Fixed Indexed Annuity Product Guide",
        "source": "product-master",
        "owner": "annuity-product-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "2.3",
        "text": (
            "The Horizon Fixed Indexed Annuity credits interest using the S&P 500 "
            "index with a 5.25 percent annual cap rate and a 0 percent floor rate. "
            "The surrender charge schedule runs 7 percent in year one, 6 percent in "
            "year two, 5 percent in year three, 4 percent in year four, 3 percent in "
            "year five, 2 percent in year six and 1 percent in year seven. "
            "The minimum premium is 10000 dollars and the maximum issue age is 85. "
            "The annuity offers an optional Guaranteed Lifetime Withdrawal Benefit rider "
            "with a 0.95 percent annual rider fee. The withdrawal benefit base grows at "
            "a 5 percent simple roll-up for up to 10 years."
        ),
    },
    {
        "doc_id": "life-term-20",
        "title": "Term Life 20 Policy Terms",
        "source": "policy-admin",
        "owner": "life-product-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "1.8",
        "text": (
            "The Summit Term Life 20 policy provides level term coverage for 20 years "
            "with a minimum face amount of 100000 dollars. The policy converts to "
            "permanent coverage without evidence of insurability before age 65. "
            "Premiums are guaranteed level for the full 20 year term. The policy "
            "includes an accelerated death benefit rider for terminal illness, paying "
            "up to 50 percent of the face amount. The free-look period is 30 days. "
            "The maximum issue age is 70 and underwriting uses a 4-class risk table."
        ),
    },
    {
        "doc_id": "retirement-401k-plan",
        "title": "Retirement Plan Services Recordkeeping Rules",
        "source": "retirement-recordkeeping",
        "owner": "retirement-plan-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "3.1",
        "text": (
            "The employer retirement plan allows employee deferrals up to the IRS "
            "limit of 23500 dollars for 2026 with a 7500 dollar catch-up for ages 50 "
            "and older. The employer match is 100 percent of the first 3 percent of "
            "pay plus 50 percent of the next 2 percent of pay. Vesting follows a 3 year "
            "cliff schedule. Loans are limited to 50 percent of the vested balance up "
            "to 50000 dollars. Hardship withdrawals require plan administrator approval "
            "and suspend deferrals for 6 months."
        ),
    },
    {
        "doc_id": "group-protection-disability",
        "title": "Group Disability Protection Summary",
        "source": "group-benefits",
        "owner": "group-protection-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "1.4",
        "text": (
            "The group short-term disability plan replaces 60 percent of weekly earnings "
            "up to 1500 dollars per week after a 14 day elimination period, for a maximum "
            "benefit period of 26 weeks. The group long-term disability plan replaces 60 "
            "percent of monthly earnings up to 10000 dollars per month after a 90 day "
            "elimination period. The definition of disability is own occupation for the "
            "first 24 months, then any occupation. Pre-existing conditions are excluded "
            "for the first 12 months of coverage."
        ),
    },
    {
        "doc_id": "annuity-rider-glwb",
        "title": "Guaranteed Lifetime Withdrawal Benefit Rider Rules",
        "source": "product-master",
        "owner": "annuity-product-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "2.3",
        "text": (
            "The Guaranteed Lifetime Withdrawal Benefit rider guarantees lifetime "
            "withdrawals once the owner reaches age 59 and a half. The withdrawal "
            "percentage is 4.5 percent of the benefit base at ages 59 to 64, 5 percent "
            "at ages 65 to 74, and 5.5 percent at age 75 and older. Withdrawals above "
            "the allowed percentage reduce the benefit base proportionally. The rider "
            "fee is 0.95 percent of the benefit base per year, deducted quarterly. "
            "The rider is available only on the Horizon Fixed Indexed Annuity."
        ),
    },
    {
        "doc_id": "claims-process-life",
        "title": "Life Claims Processing Guide",
        "source": "claims-ops",
        "owner": "claims-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "1.2",
        "text": (
            "A life claim requires a certified death certificate, the original policy "
            "or a lost-policy affidavit, and a completed claimant statement. Claims "
            "under 50000 dollars with a complete file are decided within 10 business "
            "days. Claims over 50000 dollars require a second review and are decided "
            "within 30 business days. Contested claims go to the special investigations "
            "unit when the death occurs within the 2 year contestability period."
        ),
    },
    {
        "doc_id": "data-product-contracts",
        "title": "Data Product Contract Standard",
        "source": "data-governance",
        "owner": "data-strategy-governance",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "4.0",
        "text": (
            "Every governed data product publishes a contract with its owner, grain, "
            "freshness SLA, quality rules, lineage and access policy. Freshness SLA for "
            "product-master data is 24 hours and for claims data is 4 hours. Quality "
            "rules reject records with missing owner, missing effective dates, or a "
            "contract version below the minimum supported version of 1.0. Lineage must "
            "name the source system and the ingestion job for every field. Access is "
            "granted by role and all reads of sensitive fields are logged."
        ),
    },
    {
        "doc_id": "annuity-variable-income",
        "title": "Variable Annuity Income Options",
        "source": "product-master",
        "owner": "annuity-product-team",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "contract_version": "2.0",
        "text": (
            "The Latitude Variable Annuity offers income through fixed annuitization, "
            "systematic withdrawals, or the Guaranteed Lifetime Withdrawal Benefit rider. "
            "Fixed annuitization pays a guaranteed monthly amount for life based on the "
            "annuitant age and the account value at annuitization. Systematic withdrawals "
            "allow up to 10 percent of the account value per year free of surrender "
            "charge. The variable annuity invests in 42 subaccounts across equity, "
            "fixed income and balanced funds. The mortality and expense charge is 1.25 "
            "percent per year."
        ),
    },
]

# Representative evaluation questions with the evidence a correct answer
# must cite. `expected_docs` are the documents holding the answer;
# `expected_entities` are the graph entities the answer must walk through.
EVAL_QUESTIONS = [
    {
        "id": "q1",
        "question": "What is the cap rate on the Horizon Fixed Indexed Annuity?",
        "expected_docs": ["annuity-fixed-indexed"],
        "expected_entities": ["Horizon Fixed Indexed Annuity"],
    },
    {
        "id": "q2",
        "question": "Which rider is available only on the Horizon Fixed Indexed Annuity and what is its annual fee?",
        "expected_docs": ["annuity-fixed-indexed", "annuity-rider-glwb"],
        "expected_entities": ["Guaranteed Lifetime Withdrawal Benefit", "Horizon Fixed Indexed Annuity"],
    },
    {
        "id": "q3",
        "question": "What withdrawal percentage applies at age 70 under the Guaranteed Lifetime Withdrawal Benefit rider?",
        "expected_docs": ["annuity-rider-glwb"],
        "expected_entities": ["Guaranteed Lifetime Withdrawal Benefit"],
    },
    {
        "id": "q4",
        "question": "What is the employer match formula for the retirement plan?",
        "expected_docs": ["retirement-401k-plan"],
        "expected_entities": ["Retirement Plan"],
    },
    {
        "id": "q5",
        "question": "How long does a life claim over 50000 dollars take to decide?",
        "expected_docs": ["claims-process-life"],
        "expected_entities": ["Life Claim"],
    },
    {
        "id": "q6",
        "question": "What is the surrender charge in year three for the Horizon annuity?",
        "expected_docs": ["annuity-fixed-indexed"],
        "expected_entities": ["Horizon Fixed Indexed Annuity"],
    },
    {
        "id": "q7",
        "question": "What is the freshness SLA for product-master data?",
        "expected_docs": ["data-product-contracts"],
        "expected_entities": ["Data Product Contract"],
    },
    {
        "id": "q8",
        "question": "What does the group long-term disability plan pay after the elimination period?",
        "expected_docs": ["group-protection-disability"],
        "expected_entities": ["Group Long-Term Disability"],
    },
]
