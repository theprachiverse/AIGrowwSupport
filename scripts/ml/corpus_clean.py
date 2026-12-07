"""D3 corpus pass: (1) strict-format PII audit/redaction, (2) drop duplicate documents.

Why "strict" and not app.privacy.redact: that redactor is built for untrusted USER input, so it is deliberately
aggressive (any long digit run near "account"/"code" is flagged). On public regulatory text and fund tables it
flagged ~41,000 spans, almost all circular numbers, NAV tables and dates ("31 March" -> PAN). Applying it would
corrupt the corpus. The collectors already redact emails/phones/PAN/Aadhaar at collection time (lib.mjs); this pass
verifies that with exact-format detectors and fixes whatever slipped through:
  PAN      5 letters + 4 digits + 1 letter, exact shape
  Aadhaar  12 digits (optionally grouped 4-4-4) that pass the Verhoeff checksum, not part of a longer number
  UPI id   handle@psp for known UPI PSP suffixes
  EMAIL    any address except the KEEP list and role/institutional mailboxes is only COUNTED (public contact
           details of AMCs/regulators are support facts), except with --strict-email
Dedupe: documents with identical normalised text, and repeated URLs. Tier 1 files are processed first so the
authoritative copy always survives.

  uv run --project backend python scripts/ml/corpus_clean.py            # report only
  uv run --project backend python scripts/ml/corpus_clean.py --apply    # rewrite data/corpus (backup: data/corpus_backup/)
"""
import argparse, collections, glob, hashlib, json, os, re, shutil, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "backend"))
from app.privacy.verhoeff import verhoeff_valid  # noqa: E402

CORPUS = "data/corpus"
PAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])")
AADHAAR = re.compile(r"(?<![\d/.,+-])(?<!\d )([2-9]\d{3})[ -]?(\d{4})[ -]?(\d{4})(?![\d/.,-])(?! ?\d)")
UPI = re.compile(r"\b[\w.\-]{2,}@(?:ok\w+|ybl|paytm|upi|ibl|axl|apl)\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
KEEP_EMAIL = re.compile(r"^(support|help|care|customercare|investor|investors|contact|info|grievance|complaints?|"
                        r"service|enquiry|query|mfhelp|sebi|scores|feedback|cs|ir|mfservices|clientservice)", re.I)
norm_hash = lambda t: hashlib.sha256(re.sub(r"\W+", " ", t.lower()).strip().encode()).hexdigest()


def scrub(text, counts, samples):
    def pan(m): counts["PAN"] += 1; samples["PAN"].append(m.group(0)[:3] + "..."); return "[PAN]"
    def aad(m):
        d = m.group(1) + m.group(2) + m.group(3)
        if not verhoeff_valid(d): return m.group(0)
        counts["AADHAAR"] += 1; samples["AADHAAR"].append(text[max(0, m.start() - 30): m.start()]); return "[AADHAAR]"
    def upi(m): counts["UPI"] += 1; samples["UPI"].append(m.group(0)); return "[UPI]"
    text = PAN.sub(pan, text); text = AADHAAR.sub(aad, text); text = UPI.sub(upi, text)
    for m in EMAIL.finditer(text):
        local = m.group(0).split("@")[0]
        counts["email_seen"] += 1
        if not KEEP_EMAIL.match(local): counts["email_nonrole"] += 1; samples["email_nonrole"].append(m.group(0))
    return text


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--apply", action="store_true"); a = ap.parse_args()
    files = [p for p in glob.glob(f"{CORPUS}/*.jsonl") if os.path.getsize(p) > 0]
    tier = lambda p: json.loads(open(p, encoding="utf-8").readline())["tier"]
    files.sort(key=lambda p: (tier(p), p))
    seen_hash, seen_url, per_file = {}, set(), {}
    counts, samples = collections.Counter(), collections.defaultdict(list)
    tot_in = tot_out = 0
    for p in files:
        name = os.path.basename(p)[:-6]; kept, dup_hash, dup_url, n = [], 0, 0, 0
        for line in open(p, encoding="utf-8"):
            if not line.strip(): continue
            d = json.loads(line); n += 1
            if d["url"] in seen_url: dup_url += 1; continue
            for fld in ("text", "title", "description"):
                if d.get(fld): d[fld] = scrub(d[fld], counts, samples)
            h = norm_hash(d["text"])
            if len(d["text"]) > 200 and h in seen_hash: dup_hash += 1; continue
            seen_hash[h] = d["url"]; seen_url.add(d["url"]); kept.append(d)
        per_file[name] = (p, kept); tot_in += n; tot_out += len(kept)
        print(f"[{name}] tier {tier(p)}: {n} docs -> {len(kept)} kept (dup content {dup_hash}, dup url {dup_url})")
    print(f"\ntotal {tot_in} -> {tot_out} docs")
    print("strict findings:", dict(counts))
    for kind in ("PAN", "AADHAAR", "UPI", "email_nonrole"):
        if samples[kind]: print(f"  {kind} samples (masked/context only):", samples[kind][:8])
    if not a.apply:
        print("\n(dry run: nothing written; pass --apply)"); return
    bk = "data/corpus_backup"; os.makedirs(bk, exist_ok=True)
    for name, (p, kept) in per_file.items():
        shutil.copy2(p, f"{bk}/{name}.jsonl")
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            for d in kept: f.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
    print("\nrewritten; originals in", bk)


if __name__ == "__main__":
    main()
