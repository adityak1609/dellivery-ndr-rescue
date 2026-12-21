# Evidence from the client pack

Each heading or table caption identifies the source for every figure beneath it. SQL references point to [analysis.sql](analysis.sql) and [compare.sql](compare.sql).

| Source | Scope |
|---|---|
| **B** | Client brief, lines 7–22. Business estimates, constraints and targets |
| **K** | Kick-off transcript, lines 5–31. Statements by role, with line references because there are no timestamps |
| **N** | Client `ndr_events.jsonl`. One row per reported failure |
| **G** | Client `sample_conversations.jsonl`. Aggregate metadata and supplied gold outcomes. **D** refers to development examples only |
| **S** | [Sandbox experiments](sandbox.md) and a private snapshot of the original open list, taken before writes |
| **O** | [Owner instructions](../AGENTS.md) and follow-up decisions. Proposals are marked separately |

## Shipment mix · N1–N4

**Source N.** 2,000 distinct NDRs and 2,000 distinct AWBs, all COD, across 10 brands. Attempts run from 12 Dec 2026 00:05:24 to 17 Dec 2026 00:00:18 IST. Each row here represents one shipment. Attempt numbers cannot be used to reconstruct a same-shipment transition rate.

| TMS reason | Events | Share | Attempt 1 | Attempt 2 | Language unset |
|---|---:|---:|---:|---:|---:|
| CUSTOMER_NOT_REACHABLE | 757 | 37.85% | 361 | 396 | 229 |
| ADDRESS_ISSUE | 462 | 23.10% | 240 | 222 | 142 |
| FUTURE_DELIVERY_REQUESTED | 270 | 13.50% | 145 | 125 | 93 |
| CUSTOMER_REFUSED | 266 | 13.30% | 121 | 145 | 83 |
| COD_NOT_READY | 245 | 12.25% | 118 | 127 | 66 |
| **Total** | **2,000** | **100%** | **985** | **1,015** | **613** |

- **Scheduling opportunity (N2–N3).** Unreachable plus deferred delivery gives 1,027 cases (51.35%), including 506 first attempts and 521 second attempts. This counts plausible conversations before any eligibility or consent decision.
- **Language (N4).** Hindi 675 (33.75%), English 452 (22.60%), Tamil 260 (13.00%) and unset 613 (30.65%). No explicit Hinglish tag appeared. A missing preference cannot identify someone's language.
- **Scope (N5–N6).** Brand volumes range from 164 to 232. The largest contributes 11.60%. COD amounts sum to 1,852,500 (mean 926.25 in source units). This is order value. No freight savings can be inferred.
- **Arrival rate (N8).** The busiest rolling 30 minutes contained 21 failures using attempt times. This excludes ingestion delays and says nothing about a backlog arriving at once.

## What the courier remarks add · N5 and N7

**Source N.** The subtypes below are derived from the remarks. They are cues for the opener only. The customer must confirm the action.

| Parent code | Remark category | Count | Within code | First / second |
|---|---|---:|---:|---:|
| CUSTOMER_REFUSED | Order unrecognised (“not ordered”) | 130 | 48.87% | 61 / 69 |
| CUSTOMER_REFUSED | Refusal at the door | 136 | 51.13% | 60 / 76 |
| ADDRESS_ISSUE | PIN mismatch | 176 | 38.10% | 86 / 90 |
| ADDRESS_ISSUE | Missing house number | 151 | 32.68% | 79 / 72 |
| ADDRESS_ISSUE | Landmark problem | 135 | 29.22% | 75 / 60 |

**N5 and N7.** “Not ordered” is 6.50% of all events. It has no independent reason code. Every record has a nonblank phone, address line, city and syntactically valid six-digit PIN starting with 1–9. All 462 address failures pass this check. The 176 reported mismatches explain why syntax alone cannot validate a correction.

## Labelled scenarios · G1–G4

**Source G.** All 300 conversations have unique IDs and supplied labels. The four sample language counts are English 94, Hinglish 88, Hindi 69 and Tamil 49. No shared shipment identifier links G to N. The gold mix describes scenario coverage. Sample frequencies cannot predict customer behaviour or RTO rates.

| Gold action | All G | Dev | Held out | Originating reasons in G |
|---|---:|---:|---:|---|
| reattempt | 97 | 64 | 33 | Unreachable 50, deferred 47 |
| address_update | 55 | 36 | 19 | Address 55 |
| prepaid | 31 | 20 | 11 | Cash unavailable 31 |
| rto | 26 | 17 | 9 | Refusal 26 |
| no_reply | 21 | 14 | 7 | Unreachable 12, address 9 |
| close_politely | 20 | 13 | 7 | Unreachable 12, refusal 8 |
| redirect | 18 | 11 | 7 | Unreachable 18 |
| no_promise | 17 | 11 | 6 | Refusal 11, cash unavailable 6 |
| opt_out | 15 | 14 | 1 | Unreachable 9, address 6 |
| **Total** | **300** | **200** | **100** | **9 actions** |

**G1–G4.** Of 45 refusal samples, only 26 end in RTO. All 26 have two customer turns. The development set includes order denials followed by confirmation (D). There is no separate “not ordered” gold action. All 21 silent cases have zero turns. Booking labels cover day +1 (47) and +2 (50), leaving today, day +3 and calendar boundaries for independent tests.

**PIN coverage (G1, G2, S).** Of 55 address examples, 11 require rejecting a PIN. All 11 are five digits long, so a length check catches them. The sandbox separately rejected a syntactically valid six-digit PIN as unserviceable. Include that case in independent tests. Passing the samples alone would leave that risk untested.

**Split audit (G, local manifest).** Before inspecting development examples, I froze 200 dev / 100 held-out assignments. Normalise each ordered sequence with Unicode NFKC, case folding and whitespace collapse. Keep equal nonempty sequences together across languages and reasons. Group silence by reason and language. A deterministic group allocation minimises squared deviation from one third per gold action while keeping each action in both sets. The 136 groups have zero overlap. Opt-out has only two distinct normalised sequences, giving one held-out example. Test multilingual STOP independently. The split and source-file checksum stay in `.private/split-v1.json`. Only aggregate metadata and mechanical grouping were used for the held-out set. No model evaluation or tuning has run.

## Reconciliation · N versus S

**Sources N and S, compare.sql B1–B2.** All 2,000 row positions match on reason, attempt, payment mode, COD amount and language. Shipment identity was not compared. No timestamps match. Sandbox timestamps are consistently 390,262.995 seconds later. On Sundays IST, the client has **401** historical failures including **208** second attempts. The sandbox has **394** including **201** second attempts. Keep the client figures for historical reporting. Enforce the Sunday exclusion on new bookings.

**Limits (B, N, G, S).** None of these data sources provides the complete COD denominator or final physical delivery cohort. The brief's 18% first-attempt failure estimate and 31% pilot RTO baseline therefore remain client statements. Measure actual improvement using [the proposed outcome definitions](discovery.md#measurement).

## Reproduce offline

Run the following PowerShell block from the project root with Python and SQLite JSON support. It loads both client files in memory and prints aggregates. The optional final comparison requires the original local sandbox snapshot. No network access or credentials are required.

```powershell
@'
import sqlite3
from pathlib import Path
db = sqlite3.connect(":memory:", uri=True)
db.execute("PRAGMA temp_store=MEMORY")
for table, name in [("raw_ndr","ndr_events"), ("raw_samples","sample_conversations")]:
    db.execute(f"CREATE TABLE {table}(j TEXT)")
    with Path(f"pack/{name}.jsonl").open(encoding="utf-8-sig") as f:
        db.executemany(f"INSERT INTO {table} VALUES (?)", ((s,) for s in f if s.strip()))

def run(path):
    buf = ""
    for line in Path(path).read_text(encoding="utf-8").splitlines(True):
        buf += line
        if sqlite3.complete_statement(buf):
            cur = db.execute(buf)
            if cur.description:
                print(*(c[0] for c in cur.description))
                for row in cur:
                    print(*row)
            buf = ""
    assert not buf.strip()
run("docs/analysis.sql")
if Path(".private/snapshot.sqlite").is_file():
    db.execute("ATTACH DATABASE 'file:.private/snapshot.sqlite?mode=ro' AS baseline")
    run("docs/compare.sql")
'@ | python -
```
