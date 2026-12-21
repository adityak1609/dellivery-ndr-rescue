-- B1. Run in the same session as analysis.sql with the private sandbox snapshot
-- attached as baseline. Compare non-identifying fields by original row position.
-- This does not prove shipment identity. No customer fields or identifiers are output.
SELECT (SELECT COUNT(*) FROM events) AS client_rows,
       (SELECT COUNT(*) FROM baseline.events) AS sandbox_rows,
       COUNT(*) AS aligned,
       SUM((n.reason,n.attempt,n.payment,n.cod_amount,n.lang)
           IS (b.reason,b.attempt,b.payment,b.cod_amount,b.lang)) AS matching_five_fields,
       SUM(n.attempted_at=b.attempted_at) AS equal_timestamps,
       MIN(ROUND((julianday(b.attempted_at)-julianday(n.attempted_at))*86400,3)) AS min_shift_s,
       MAX(ROUND((julianday(b.attempted_at)-julianday(n.attempted_at))*86400,3)) AS max_shift_s
FROM events AS n JOIN baseline.events AS b USING (seq);

-- B2. Sunday counts can move even if reason codes and attempt numbers match.
SELECT 'pack' AS source, COUNT(*) AS sunday_ist, SUM(attempt=2) AS second
FROM events WHERE strftime('%w',attempted_at,'+330 minutes')='0'
UNION ALL
SELECT 'sandbox', COUNT(*), SUM(attempt=2)
FROM baseline.events WHERE strftime('%w',attempted_at,'+330 minutes')='0';
