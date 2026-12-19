"""Play Store review collector (research §4). Run by hand to write a CSV, or called by the weekly loop for a week
that has no stored reviews (PLAY_STORE_FETCH=true).

Usage (from backend/):
    uv run python -m app.scripts.collect_reviews --weeks 12
    uv run python -m app.scripts.collect_reviews --week 2026-W48

Policy: public store page only, no login, a delay between pages, only the fields we need.
Reviewer name, avatar, developer replies and thumbs-up counts are dropped. Review text passes
through the privacy firewall (`redact()`) BEFORE anything is written. Output goes to the
gitignored data/incoming/.

Keeps English-language, emoji-free reviews only (project decision, 2026-12-06):
  * reviews containing Devanagari (Hindi script) or Hinglish are dropped
  * reviews containing any emoji are dropped
Latin-script Hindi ("Hinglish") is dropped with a marker-word heuristic (is_hinglish).
"""

import argparse
import csv
import importlib.metadata
import json
import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

from google_play_scraper import Sort, reviews

from app.privacy.types import redact

APP_ID = "com.nextbillion.groww"
IST = timezone(timedelta(hours=5, minutes=30))  # India has no DST, so a fixed offset is exact
OUT_DIR = Path(__file__).resolve().parents[3] / "data" / "incoming"

DEVANAGARI = re.compile("[ऀ-ॿ]")
EMOJI = re.compile(
    "["
    "\U0001f000-\U0001faff"  # pictographs, emoticons, transport, symbols, extended-A
    "☀-➿"  # misc symbols and dingbats
    "⬀-⯿"  # arrows and stars
    "\U0001f1e6-\U0001f1ff"  # regional-indicator flags
    "️‍⃣"  # variation selector, ZWJ, keycap
    "←-⇿⌀-⏿⤴⤵■-◿"
    "〰〽㊗㊙©®‼⁉™"
    "]"
)

# Latin-script Hindi ("Hinglish"). Only words that are NOT also common English ("me", "to", "hi", "par" are left out).
HINGLISH = frozenset(
    "hai hain hoga hogaya hota hoti hote tha thi the-hai nahi nahin nhi aur bhi ye yeh woh wo ko ke ka ki "
    "se mein mai main kuch bahut bohot bahot accha acha achha achi bekar bakwas kya kyu kyun kaise kab kaha "
    "karo karna karne kar raha rahe rha rhi rahi paisa paise wala wali lekin magar abhi sab sabhi mera meri "
    "mujhe mujhko hume humko aap apna apne tum tumhara bhai yaar jaldi bilkul sirf sach ho-gaya gaya gayi "
    "diya diye liya liye dena lena milta milega chahiye chahta lagta lagti dikhta karta karti hua hui hue "
    "isme usme iska uska isko unka agar toh jyada zyada thoda bahar andar dhanyawad shukriya "
    "bhut krta krna krne krti jb thik theek fayda dusari dusra maamle hun hoon ek-hi ghatiya dhatiya kharab".split()
)
_WORD = re.compile(r"[a-z]+")


def is_hinglish(text: str) -> bool:
    words = _WORD.findall(text.lower())
    hits = sum(w in HINGLISH for w in words)
    return hits >= 3 or (hits >= 2 and hits / max(len(words), 1) >= 0.2)


def to_ist(at: datetime) -> datetime:
    """google-play-scraper returns a NAIVE datetime built with fromtimestamp(), i.e. in this
    machine's local zone. Interpret it as local, then convert to IST. Never shifts the date."""
    return at.astimezone(IST) if at.tzinfo else at.astimezone(UTC).astimezone(IST)


def week_bounds(spec: str) -> tuple[date, date]:
    year, wk = spec.upper().split("-W")
    start = date.fromisocalendar(int(year), int(wk), 1)
    return start, start + timedelta(days=6)


def wk(d: date) -> str:
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def collect(
    start: date,
    end: date,
    *,
    delay: float = 1.5,
    max_reviews: int = 150_000,
    log: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Read the public Play Store page newest-first back to `start`; keep English, emoji-free, redacted reviews in
    [start, end]. Returns (rows, stats). Also used by the weekly loop when a week has no stored reviews."""
    today = datetime.now(IST).date()
    seen: set[str] = set()
    rows: list[dict[str, object]] = []
    stats = {
        "fetched": 0,
        "in_window": 0,
        "dropped_hindi": 0,
        "dropped_emoji": 0,
        "dropped_empty": 0,
        "redacted_rows": 0,
        "duplicates": 0,
    }
    token = None
    done = False
    while not done and stats["fetched"] < max_reviews:
        page, token = reviews(APP_ID, lang="en", country="in", sort=Sort.NEWEST, count=200, continuation_token=token)
        if not page:
            break
        last = today
        for r in page:
            stats["fetched"] += 1
            d = last = to_ist(r["at"]).date()
            if d < start - timedelta(days=1):  # a one-day buffer, per research §4
                done = True
                continue
            if not start <= d <= end:
                continue
            stats["in_window"] += 1
            rid, text = r["reviewId"], (r["content"] or "").strip()
            if rid in seen:
                stats["duplicates"] += 1
                continue
            seen.add(rid)
            if DEVANAGARI.search(text) or is_hinglish(text):
                stats["dropped_hindi"] += 1
                continue
            if EMOJI.search(text):
                stats["dropped_emoji"] += 1
                continue
            if not text:
                stats["dropped_empty"] += 1
                continue
            res = redact(text)  # PII out before the row exists anywhere
            stats["redacted_rows"] += res.had_pii
            rows.append(
                {
                    "review_id": rid,
                    "date": d.isoformat(),
                    "iso_week": wk(d),
                    "rating": r["score"],
                    "text": str(res.text),
                    "app_version": r.get("reviewCreatedVersion") or r.get("appVersion") or "",
                }
            )
        if log:
            log(f"fetched={stats['fetched']} kept={len(rows)} reached={last}")
        if token is None:
            break
        time.sleep(delay)
    return rows, stats


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--weeks", type=int, default=12, help="last N full ISO weeks (default 12)")
    g.add_argument("--week", help="one explicit ISO week, e.g. 2026-W48")
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between pages")
    ap.add_argument("--max-reviews", type=int, default=150_000, help="safety cap on reviews read")
    a = ap.parse_args()

    today = datetime.now(IST).date()
    if a.week:
        start, end = week_bounds(a.week)
        tag = a.week.upper()
    else:  # N complete ISO weeks ending last Sunday
        this_monday = today - timedelta(days=today.weekday())
        start, end = this_monday - timedelta(weeks=a.weeks), this_monday - timedelta(days=1)
        tag = f"{wk(start)}_to_{wk(end)}"

    rows, stats = collect(start, end, delay=a.delay, max_reviews=a.max_reviews, log=lambda m: print(m, flush=True))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda x: (str(x["date"]), str(x["review_id"])))
    csv_path = OUT_DIR / f"reviews-{tag}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        cols = ["review_id", "date", "iso_week", "rating", "text", "app_version"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    per_week: dict[str, int] = {}
    for x in rows:
        per_week[str(x["iso_week"])] = per_week.get(str(x["iso_week"]), 0) + 1
    lib = importlib.metadata.version("google-play-scraper")
    meta = {
        "app": APP_ID,
        "library": f"google-play-scraper {lib}",
        "collected_at": datetime.now(IST).isoformat(timespec="seconds"),
        "window": [start.isoformat(), end.isoformat()],
        "timezone": "IST (naive library timestamps read as machine-local time)",
        "filters": ["devanagari", "emoji"],
        "rows": len(rows),
        "per_week": per_week,
        **stats,
    }
    (OUT_DIR / f"reviews-{tag}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    print(f"wrote {csv_path}")


if __name__ == "__main__":
    main()
