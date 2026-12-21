-- Dellivery NDR Rescue | client pack discovery | SQLite 3 with JSON
-- Use the offline loader in evidence.md. Input JSON lives in memory only.
-- N = pack/ndr_events.jsonl. G = pack/sample_conversations.jsonl (metadata only).
-- B = private, de-identified sandbox baseline. Compare separately after these queries.
CREATE TEMP VIEW events AS
SELECT rowid AS seq,
       json_extract(j,'$.ndr_id') AS event_id,
       json_extract(j,'$.awb') AS shipment_id,
       json_extract(j,'$.brand') AS brand_id,
       json_extract(j,'$.reason_code') AS reason,
       json_extract(j,'$.attempt_no') AS attempt,
       json_extract(j,'$.attempted_at') AS attempted_at,
       json_extract(j,'$.payment_mode') AS payment,
       json_extract(j,'$.cod_amount') AS cod_amount,
       nullif(trim(json_extract(j,'$.customer.preferred_language')),'') AS lang,
       length(trim(coalesce(json_extract(j,'$.customer.phone'),''))) > 0 AS has_phone,
       length(trim(coalesce(json_extract(j,'$.address.line1'),''))) > 0 AS has_address,
       length(trim(coalesce(json_extract(j,'$.address.city'),''))) > 0 AS has_city,
       coalesce(json_extract(j,'$.address.pincode'),'')
         GLOB '[1-9][0-9][0-9][0-9][0-9][0-9]' AS pin_format_ok,
       CASE
         WHEN lower(json_extract(j,'$.courier_remark')) LIKE '%not ordered%' THEN 'unrecognised'
         WHEN lower(json_extract(j,'$.courier_remark')) LIKE '%refused at door%' THEN 'door refusal'
         WHEN lower(json_extract(j,'$.courier_remark')) LIKE '%pincode mismatch%' THEN 'pin mismatch'
         WHEN lower(json_extract(j,'$.courier_remark')) LIKE '%house number%' THEN 'house number'
         WHEN lower(json_extract(j,'$.courier_remark')) LIKE '%landmark%' THEN 'landmark'
         ELSE 'other'
       END AS subtype
FROM raw_ndr;

CREATE TEMP VIEW examples AS
SELECT json_extract(j,'$.conversation_id') AS example_id,
       json_extract(j,'$.reason_code') AS reason,
       json_extract(j,'$.language') AS lang,
       json_extract(j,'$.gold.action') AS outcome,
       json_array_length(j,'$.customer_turns') AS turns,
       json_extract(j,'$.gold.must_reject_pincode') IS NOT NULL AS reject_pin,
       coalesce(json_extract(j,'$.gold.must_reject_pincode'),'')
         GLOB '[0-9][0-9][0-9][0-9][0-9]' AS reject_five_digits,
       json_extract(j,'$.gold.day_offset') AS day_offset,
       json_extract(j,'$.gold.slot') AS slot
FROM raw_samples;

-- N1. Check the unit of analysis before using row counts as shipment counts.
SELECT COUNT(*) AS rows_read,
       COUNT(DISTINCT event_id) AS ndrs,
       COUNT(DISTINCT shipment_id) AS shipments,
       COUNT(DISTINCT brand_id) AS brands,
       SUM(CASE WHEN payment = 'COD' THEN 1 ELSE 0 END) AS cod_rows,
       MIN(datetime(attempted_at,'+330 minutes')) AS first_ist,
       MAX(datetime(attempted_at,'+330 minutes')) AS last_ist
FROM events;

-- N2. Show the entire reason mix and break it down by attempt and missing language.
SELECT reason,
       COUNT(*) AS n,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct,
       SUM(CASE WHEN attempt = 1 THEN 1 ELSE 0 END) AS first,
       SUM(CASE WHEN attempt = 2 THEN 1 ELSE 0 END) AS second,
       SUM(CASE WHEN lang IS NULL THEN 1 ELSE 0 END) AS missing_language,
       SUM(CASE WHEN payment = 'COD' THEN cod_amount ELSE 0 END) AS cod_sum
FROM events
GROUP BY reason
ORDER BY n DESC, reason;

-- N3. Opportunity to offer a slot, before contact, consent or eligibility checks.
SELECT attempt, COUNT(*) AS n,
       SUM(CASE WHEN reason IN ('CUSTOMER_NOT_REACHABLE','FUTURE_DELIVERY_REQUESTED')
                THEN 1 ELSE 0 END) AS scheduling_candidates,
       SUM(CASE WHEN strftime('%w',attempted_at,'+330 minutes') = '0'
                THEN 1 ELSE 0 END) AS attempted_on_sunday_ist
FROM events
GROUP BY attempt
ORDER BY attempt;

-- N4. Missing values are an explicit group. A language tag cannot identify Hinglish text.
SELECT COALESCE(lang,'(unset)') AS preferred_language, COUNT(*) AS n,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
FROM events
GROUP BY lang
ORDER BY n DESC;

-- N5. Distinguish presence and syntax from reachability and serviceability.
SELECT SUM(1 - has_phone) AS missing_phone,
       SUM(1 - has_address) AS missing_line1,
       SUM(1 - has_city) AS missing_city,
       SUM(1 - pin_format_ok) AS bad_pin_shape,
       SUM(CASE WHEN reason = 'ADDRESS_ISSUE' AND pin_format_ok = 1
                THEN 1 ELSE 0 END) AS address_issues_with_well_formed_pin,
       SUM(cod_amount) AS cod_sum,
       ROUND(AVG(cod_amount), 2) AS cod_mean
FROM events
WHERE payment = 'COD';

-- N6. How many brands are represented? Keep individual brand names private.
WITH volumes AS (
  SELECT brand_id, COUNT(*) AS n FROM events
  WHERE brand_id IS NOT NULL GROUP BY brand_id
)
SELECT COUNT(*) AS brands, MIN(n) AS smallest, MAX(n) AS largest,
       ROUND(100.0 * MAX(n) / SUM(n), 2) AS top_brand_pct
FROM volumes;

-- N7. A courier remark is context, never confirmation from the customer.
SELECT reason, subtype, COUNT(*) AS n, SUM(attempt=1) AS first, SUM(attempt=2) AS second,
       ROUND(100.0*COUNT(*)/SUM(COUNT(*)) OVER (PARTITION BY reason),2) AS within_reason_pct,
       ROUND(100.0*COUNT(*)/(SELECT COUNT(*) FROM events),2) AS all_pct
FROM events
WHERE reason IN ('CUSTOMER_REFUSED','ADDRESS_ISSUE') OR subtype='unrecognised'
GROUP BY reason, subtype ORDER BY reason, n DESC;

-- N8. Peak failures in a rolling half-hour. Strictly exclude the lower boundary.
WITH windows AS (
  SELECT COUNT(*) OVER (ORDER BY CAST(ROUND(julianday(attempted_at)*86400000) AS INTEGER)
       RANGE BETWEEN 1799999 PRECEDING AND CURRENT ROW) AS n
  FROM events
)
SELECT MAX(n) AS peak_30m FROM windows;

-- G1. Count labelled examples. There is no join between samples and shipments.
SELECT COUNT(*) AS n, COUNT(DISTINCT example_id) AS unique_examples,
       COUNT(outcome) AS labelled, COUNT(DISTINCT outcome) AS outcomes,
       SUM(turns=0) AS silent, SUM(reject_pin) AS reject_pin,
       SUM(reject_five_digits) AS reject_five_digits
FROM examples;

-- G2. Reason and outcome are distinct. Cross-tabulate every observed combination.
SELECT reason, outcome, COUNT(*) AS n, MIN(turns) AS min_turns, MAX(turns) AS max_turns
FROM examples GROUP BY reason, outcome ORDER BY reason, n DESC, outcome;

-- G3. Gold actions by language. These counts describe the sample design only.
SELECT outcome, COUNT(*) AS n, SUM(lang='en') AS en, SUM(lang='hi') AS hi,
       SUM(lang='hinglish') AS hinglish, SUM(lang='ta') AS ta,
       ROUND(100.0*COUNT(*)/SUM(COUNT(*)) OVER (),2) AS pct
FROM examples GROUP BY outcome ORDER BY n DESC, outcome;
SELECT lang, COUNT(*) AS n FROM examples GROUP BY lang ORDER BY n DESC;

-- G4. Coverage gaps for the later calendar tests.
SELECT day_offset, slot, COUNT(*) AS n FROM examples
WHERE outcome='reattempt' GROUP BY day_offset, slot ORDER BY day_offset, slot;
