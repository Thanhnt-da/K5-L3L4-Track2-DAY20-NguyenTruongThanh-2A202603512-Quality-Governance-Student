-- Q01
SELECT DISTINCT e.unit_id FROM scope e
LEFT JOIN ledger l USING (order_id, source_seq)
-- Missing ledger row (l.order_id IS NULL) or an amount that differs from the ledger.
WHERE l.order_id IS NULL
   OR e.amount_vnd IS DISTINCT FROM l.amount_vnd
-- Q02
SELECT DISTINCT e.unit_id FROM scope e
LEFT JOIN status_snapshot s USING (order_id, cutoff_utc)
-- No snapshot row at the same cutoff, or a status that differs from the snapshot.
WHERE s.order_id IS NULL
   OR e.status IS DISTINCT FROM s.status
-- Q03
SELECT unit_id FROM scope
-- NULL, empty, or only whitespace (RE2 \s covers space, tab, CR, LF, FF).
WHERE customer_id IS NULL
   OR regexp_full_match(customer_id, '\s*')
-- Q04
SELECT unit_id FROM scope
-- Original type must be an integer; amount present and non-negative; status in the domain.
WHERE amount_is_integer IS NOT TRUE
   OR amount_vnd IS NULL
   OR amount_vnd < 0
   OR status IS NULL
   OR status NOT IN ('pending', 'paid', 'cancelled', 'refunded')
-- Q05
SELECT unit_id FROM scope
GROUP BY order_id, source_seq, unit_id
-- A source key seen on more than one row is a duplicate; each key counts once.
HAVING count(*) > 1
-- Q06
SELECT unit_id FROM scope
-- Received before it happened (< 0 s) or more than 300 s after it happened.
WHERE ingest_ts - event_at < INTERVAL 0 SECOND
   OR ingest_ts - event_at > INTERVAL 300 SECOND
