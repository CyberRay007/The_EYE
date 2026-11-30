"""Record a human review decision for a flag.

Usage:
  python review.py <lat_lon> <status> "note"   e.g. python review.py 5.00000_6.00000 rejected "legal flow station"
  python review.py --list                       show the latest status of every reviewed flag
  python review.py --summary                    counts per status and the field hit rate

Statuses: unreviewed, rejected, needs_field_check, field_verified_likely,
field_verified_not. Decisions are appended to data/reviews.csv (git-ignored:
it holds locations). report.py shows the latest status in each report.
"""

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
REVIEWS = HERE / "data" / "reviews.csv"
STATUSES = ("unreviewed", "rejected", "needs_field_check", "field_verified_likely", "field_verified_not")
FIELDS = ["key", "status", "note", "time_utc"]


def latest(path=REVIEWS):
    """{key: row} with the most recent decision per flag; append-only log, last row wins."""
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {r["key"]: r for r in csv.DictReader(f)}


def record(key, status, note, path=REVIEWS):
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    path = Path(path)
    path.parent.mkdir(exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({"key": key, "status": status, "note": note,
                    "time_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})


def summary(reviews):
    """Counts per status and the field hit rate: likely / (likely + not), None before any field check."""
    counts = {s: 0 for s in STATUSES}
    for r in reviews.values():
        counts[r["status"]] += 1
    checked = counts["field_verified_likely"] + counts["field_verified_not"]
    return counts, (counts["field_verified_likely"] / checked if checked else None)


def main():
    if sys.argv[1:] == ["--summary"]:
        counts, rate = summary(latest())
        for status, n in counts.items():
            print(f"{status:24} {n}")
        checked = counts["field_verified_likely"] + counts["field_verified_not"]
        print(f"field hit rate: {rate:.0%} of {checked} field-checked" if rate is not None
              else "field hit rate: none yet (no field checks recorded)")
        return
    if sys.argv[1:] == ["--list"]:
        for key, r in latest().items():
            print(f"{key}  {r['status']}  {r['time_utc']}  {r['note']}")
        return
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    try:
        record(*sys.argv[1:])
    except ValueError as err:
        sys.exit(str(err))
    print(f"{sys.argv[1]}: {sys.argv[2]}")


if __name__ == "__main__":
    main()
