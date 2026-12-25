# Data Extraction Proof

Honest demo with fake sample data only. No real customer data, no secrets,
no web scraping. Messages are supplied as a local JSON file, the way a
business would export enquiries it already received with permission.

## What it does

Turns messy customer messages into clean structured records:

`name · service · date · quantity (guests/items) · phone · email · status`

Safety rules built in:

- **Never invents missing information.** Missing name, service, date, or
  contact details are marked missing, confidence drops, and the record is
  sent to **human review** with a clear reason.
- **Confidence score** on every record.
- **Duplicate check** (same contact + service + date) — duplicates are
  skipped and logged, never double-booked.
- **Accuracy report** measured field-by-field against an expected sample.
- **Audit log** (JSON lines) of every extraction and duplicate decision.
- Outputs: `output/records.json`, `output/records.csv`, `output/audit.log.jsonl`.

## Run

```bash
python3 data_extractor.py            # uses sample files, demo date 2026-12-25
python3 -m unittest discover -s tests -v
```

Python standard library only. No dependencies, no API keys.

## Example

Input: "Hello, I am Marie Ndi. I need a hotel room tomorrow for 2 people.
My number is +237 652 000 001."

Record: Marie Ndi · hotel room · 2026-12-26 · quantity 2 · +237652000001 ·
confidence 0.95 · ready.

Input with missing details ("I need a website, how much?") is **not**
guessed — it is flagged for human review.

## Production replacement points

- Replace the rule-based extractor with an LLM structured-output step
  (Claude/Gemini) behind the same schema, confidence, and human-review gate.
- Replace sample JSON input with the client's own permitted sources:
  website form, WhatsApp Business inbox export, email, or CRM — always
  within each platform's terms of use. No scraping that violates terms.
- Replace file output with Google Sheets / CRM / database writes.
- Add authentication, consent/retention rules, and PII masking before any
  real customer data is processed.

## Limitations

- Demo only: keyword/regex rules miss unusual wording; that is exactly why
  low-confidence records go to a human instead of being guessed.
- Relative dates ("tomorrow", "in 3 days") resolve against a reference
  date and lose a little confidence by design.
- Accuracy is measured on a small fake sample, not claimed for real data.
