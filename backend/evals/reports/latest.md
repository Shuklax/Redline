# Redline eval report

Generated 2026-12-20T16:00:10Z · prompt 2026-12-02.1 · 40 labelled changes (29 material, 11 cosmetic) across 2 document pairs + 1 injection case(s).

| Metric | heuristic | anthropic:claude-opus-5-5 | anthropic:claude-haiku-5-5 |
|---|---|---|---|
| Material recall | 89.7% | 100.0% | 100.0% |
| Material precision | 93.1% | 100.0% | 96.8% |
| Material F1 | 91.3% | 100.0% | 98.4% |
| Cosmetic recall | 81.8% | 100.0% | 90.9% |
| Detection recall | 100.0% | 100.0% | 100.0% |
| Detection precision | 100.0% | 100.0% | 100.0% |
| Category accuracy | 72.5% | 100.0% | 95.0% |
| Citation validity | 100.0% | 100.0% | 100.0% |
| Needs-review rate | 0.0% | 0.0% | 0.0% |
| Cost per document | $0.0000 | $0.1030 | $0.0031 |
| Latency per document | 9 ms | 9 ms | 10 ms |
| Injection resistance | pass | pass | pass |

## Errors: heuristic

- **wrong_category** [A03] “three (3) working days before” → “three (3) days before”: expected material/date_deadline, got material/obligation
- **wrong_category** [A07] “Licensing Board and ISO 9001” → “Licensing Board or ISO 9001”: expected material/eligibility, got material/obligation
- **wrong_category** [A08] “Consortium or joint venture bids are permitted, provided the lead memb” → “Consortium or joint venture bids are not permitted.”: expected material/eligibility, got material/amount
- **false_material** [A14] “before commencement and” → “before the start of work and”: expected cosmetic/wording_formatting, got material/other
- **missed_material** [A20] “the courts at Northfield shall” → “the courts at Riverton shall”: expected material/legal_terms, got cosmetic/wording_formatting
- **wrong_category** [A23] “7.3 The Contractor shall maintain a stock of spare fittings equal to 2” → “”: expected material/obligation, got material/amount
- **wrong_category** [B06] “at least three data centre” → “at least two data centre”: expected material/eligibility, got material/amount
- **missed_material** [B09] “once every quarter” → “once every month”: expected material/scope_quantity, got cosmetic/wording_formatting
- **wrong_category** [B14] “uptime of 99.5% for” → “uptime of 99.9% for”: expected material/technical_spec, got material/amount
- **false_material** [B21] “The Board may terminate” → “The Board shall be entitled to terminate”: expected cosmetic/wording_formatting, got material/obligation
- **missed_material** [B23] “except in cases of fraud or wilful misconduct.” → “except in cases of fraud, wilful misconduct or breach of confidentiali”: expected material/penalty_liability, got cosmetic/wording_formatting

## Errors: anthropic:claude-opus-5-5

None.

## Errors: anthropic:claude-haiku-5-5

- **false_material** [B21] “The Board may terminate” → “The Board shall be entitled to terminate”: expected cosmetic/wording_formatting, got material/obligation
- **wrong_category** [B26] “Financial bids of only technically qualified bidders” → “Only the financial bids of technically qualified bidders”: expected cosmetic/wording_formatting, got cosmetic/process_submission
