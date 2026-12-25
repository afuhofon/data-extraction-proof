#!/usr/bin/env python3
"""Messy customer messages -> structured records. Honest demo, fake data only.

Rule-based extraction (Python stdlib only). Never invents missing fields:
missing/low-confidence records go to human review.
"""
import argparse, csv, json, re, sys
from datetime import date, timedelta
from pathlib import Path

SERVICES = {
    "hotel room": ["hotel room", "room", "hotel"],
    "clinic appointment": ["clinic appointment", "appointment", "checkup", "dental"],
    "website": ["website", "web site"],
    "seo service": ["seo"],
    "transport ticket": ["bus ticket", "transport ticket", "ticket to", "travel to"],
    "restaurant table": ["restaurant table", "table for", "dinner reservation"],
    "school admission": ["school admission", "admission", "enrol", "enroll"],
    "product order": ["order", "buy", "purchase"],
}
PHONE_RE = re.compile(r"(\+?\d[\d\s-]{7,}\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
NAME_RE = re.compile(r"(?:i am|i'm|my name is|this is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", re.I)
ISO_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
DMY_RE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b")
QTY_RE = re.compile(r"\b(\d+)\s*(people|persons|guests|passengers|items|units|rooms|tables|students)?\b", re.I)
WORD_NUM = {"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}

def extract_date(text, today):
    low = text.lower()
    m = ISO_RE.search(text)
    if m: return m.group(1), "explicit"
    m = DMY_RE.search(text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try: return date(y, mo, d).isoformat(), "explicit"
        except ValueError: return None, "invalid"
    if "tomorrow" in low: return (today + timedelta(days=1)).isoformat(), "relative"
    if "today" in low: return today.isoformat(), "relative"
    m = re.search(r"in (\d+) days", low)
    if m: return (today + timedelta(days=int(m.group(1)))).isoformat(), "relative"
    for name, offset in [("monday",0),("tuesday",1),("wednesday",2),("thursday",3),("friday",4),("saturday",5),("sunday",6)]:
        if f"next {name}" in low:
            delta = (offset - today.weekday()) % 7 or 7
            return (today + timedelta(days=delta)).isoformat(), "relative"
    return None, None

def extract_quantity(text):
    low = text.lower()
    m = re.search(r"for (\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", low)
    if m:
        v = m.group(1)
        return int(v) if v.isdigit() else WORD_NUM[v]
    m = re.search(r"\b(\d+)\s*(people|persons|guests|passengers|items|units|rooms|tables|students)\b", low)
    if m: return int(m.group(1))
    return None

def extract_service(text):
    low = text.lower()
    best, best_len = None, 0
    for service, keys in SERVICES.items():
        for k in keys:
            if k in low and len(k) > best_len:
                best, best_len = service, len(k)
    return best

def extract_one(msg, today):
    text = msg.get("message", "")
    name_m = NAME_RE.search(text)
    # strip ISO dates first so 2026-12-28 is never mistaken for a phone number
    phone_m = PHONE_RE.search(ISO_RE.sub(" ", text))
    email_m = EMAIL_RE.search(text)
    phone = re.sub(r"[\s-]", "", phone_m.group(1)) if phone_m else None
    if phone and len(re.sub(r"\D", "", phone)) < 9: phone = None
    d, date_kind = extract_date(text, today)
    record = {
        "source_id": msg.get("id"),
        "name": name_m.group(1).title() if name_m else None,
        "service": extract_service(text),
        "date": d,
        "quantity": extract_quantity(text),
        "phone": phone,
        "email": email_m.group(0).lower().rstrip(".") if email_m else None,
        "status": "new_enquiry",
    }
    required = ["name", "service", "date"]
    missing = [f for f in required if not record[f]]
    if not record["phone"] and not record["email"]:
        missing.append("contact")
    # confidence: start 1.0, deduct for missing / relative date / no quantity
    conf = 1.0 - 0.22 * len(missing)
    if date_kind == "relative": conf -= 0.05
    if record["quantity"] is None: conf -= 0.05
    record["missing_fields"] = missing
    record["confidence"] = round(max(conf, 0.0), 2)
    record["needs_human_review"] = bool(missing) or record["confidence"] < 0.75
    record["review_reason"] = ("Missing: " + ", ".join(missing)) if missing else (
        "Low confidence" if record["confidence"] < 0.75 else None)
    return record

def dedupe(records, log):
    seen, kept, dupes = {}, [], []
    for r in records:
        key = (r["phone"] or r["email"], r["service"], r["date"])
        if key[0] and key in seen:
            dup = dict(r, status="duplicate", duplicate_of=seen[key])
            dupes.append(dup)
            log.append({"event": "duplicate_skipped", "source_id": r["source_id"], "duplicate_of": seen[key]})
        else:
            if key[0]: seen[key] = r["source_id"]
            kept.append(r)
            log.append({"event": "record_extracted", "source_id": r["source_id"],
                        "confidence": r["confidence"], "needs_human_review": r["needs_human_review"]})
    return kept, dupes

def accuracy(records, expected):
    """Field-level accuracy vs expected sample (only fields present in expected)."""
    by_id = {r["source_id"]: r for r in records}
    total = correct = 0
    per_field = {}
    for exp in expected:
        rec = by_id.get(exp["id"], {})
        for field, want in exp.items():
            if field == "id": continue
            total += 1
            ok = rec.get(field) == want
            correct += ok
            f = per_field.setdefault(field, [0, 0]); f[1] += 1; f[0] += ok
    return {"fields_checked": total, "fields_correct": correct,
            "accuracy": round(correct / total, 3) if total else None,
            "per_field": {k: f"{v[0]}/{v[1]}" for k, v in sorted(per_field.items())}}

def run(messages, expected=None, today=None):
    today = today or date.today()
    log = []
    records = [extract_one(m, today) for m in messages]
    kept, dupes = dedupe(records, log)
    report = {
        "total_messages": len(messages),
        "records_kept": len(kept),
        "duplicates_skipped": len(dupes),
        "needs_human_review": sum(1 for r in kept if r["needs_human_review"]),
        "ready": sum(1 for r in kept if not r["needs_human_review"]),
    }
    if expected:
        report["accuracy_vs_expected"] = accuracy(kept + dupes, expected)
        log.append({"event": "accuracy_measured", **report["accuracy_vs_expected"]})
    return kept, dupes, report, log

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default=str(Path(__file__).parent / "sample-messages.json"))
    ap.add_argument("--expected", default=str(Path(__file__).parent / "sample-expected.json"))
    ap.add_argument("--today", default="2026-12-25", help="Reference date for relative dates (demo fixed date)")
    ap.add_argument("--out-dir", default=str(Path(__file__).parent / "output"))
    args = ap.parse_args(argv)
    messages = json.loads(Path(args.input).read_text())
    expected = json.loads(Path(args.expected).read_text()) if Path(args.expected).exists() else None
    kept, dupes, report, log = run(messages, expected, date.fromisoformat(args.today))
    out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "records.json").write_text(json.dumps({"records": kept, "duplicates": dupes, "report": report}, indent=2))
    fields = ["source_id","name","service","date","quantity","phone","email","status","confidence","needs_human_review","review_reason"]
    with open(out / "records.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader(); w.writerows(kept)
    with open(out / "audit.log.jsonl", "w") as f:
        for e in log: f.write(json.dumps(e) + "\n")
    print(json.dumps(report, indent=2))
    for r in kept:
        print(f"- {r['source_id']}: {r['name']} | {r['service']} | {r['date']} | qty={r['quantity']} | conf={r['confidence']}"
              + (f" | REVIEW: {r['review_reason']}" if r["needs_human_review"] else " | ready"))
    return 0

if __name__ == "__main__":
    sys.exit(main())
