-- Data-quality profiling checks (DQ-01 .. DQ-11).
-- Each query returns the offending rows. Run against SQLite locally;
-- the same SQL runs unchanged against any SQL warehouse.

-- DQ-01 Borrower risk rating must be present
SELECT borrower_id, name, source_system FROM borrowers WHERE risk_rating IS NULL;

-- DQ-02 Loan outstanding amount must be present
SELECT loan_id, source_system FROM loans WHERE outstanding_amt IS NULL;

-- DQ-03 Loan id must be unique
SELECT loan_id, COUNT(*) AS n FROM loans GROUP BY loan_id HAVING n > 1;

-- DQ-04 Outstanding amount must be zero or positive
SELECT loan_id, outstanding_amt, source_system FROM loans WHERE outstanding_amt < 0;

-- DQ-05 Outstanding amount must not exceed commitment
SELECT loan_id, outstanding_amt, commitment_amt, source_system FROM loans
WHERE outstanding_amt > commitment_amt;

-- DQ-06 Maturity date must be after origination date
SELECT loan_id, origination_date, maturity_date, source_system FROM loans
WHERE maturity_date <= origination_date;

-- DQ-07 Every loan must point at a known borrower
SELECT loan_id, borrower_id, source_system FROM loans
WHERE borrower_id NOT IN (SELECT borrower_id FROM borrowers);

-- DQ-08 Every payment must point at a known loan
SELECT payment_id, loan_id, source_system FROM payments
WHERE loan_id NOT IN (SELECT DISTINCT loan_id FROM loans);

-- DQ-09 Payment amounts must be positive
SELECT payment_id, amount, source_system FROM payments WHERE amount <= 0;

-- DQ-10 Risk rating must be in the 1-6 scale
SELECT borrower_id, risk_rating FROM borrowers
WHERE risk_rating IS NOT NULL AND (risk_rating < 1 OR risk_rating > 6);

-- DQ-11 Facility type must be a known type
SELECT loan_id, facility_type FROM loans
WHERE facility_type NOT IN ('Term Loan', 'Revolver', 'CRE');
