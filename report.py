"""Write a one-page draft evidence report per flag with a local model.

Usage: python report.py [--flags out/flags-<date>.csv] [--top 3] [--model qwen2.5:7b]

Runs OpenJarvis (OpenJarvis/.venv) against Ollama, fully local. Reads the
flag rows and the chips that chips.py saved, writes
out/reports/<lat>_<lon>.md. Every report is a DRAFT for human review.
"""

import argparse
import csv
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from review import latest

HERE = Path(__file__).parent
JARVIS = HERE / "OpenJarvis" / ".venv" / ("Scripts/jarvis.exe" if sys.platform == "win32" else "bin/jarvis")

RULES = """You draft one-page evidence notes for Oju, an open satellite monitoring
project. Rules:
- Say "likely" or "possible". Never say "confirmed", "illegal" as fact, or name
  any person, company or community as responsible.
- Use only the facts given. Do not invent places, dates, owners or numbers.
- You cannot see the image chips. Never describe what they show; say a human
  reviewer must compare them.
- Never say "high likelihood" or rate confidence yourself; the flag kind is
  the only rating.
- Never suggest interviewing or contacting local people. Field teams are NGO
  or media partners and their safety comes first.
- Explain the other innocent explanations (bush burning, legal gas flaring,
  farm clearing, industrial heat) and what would tell them apart.
- Do not repeat or restate any numbers or dates; the facts are printed
  above your text already.
Write ONLY one section: a "## Other explanations" heading, then a short
paragraph or bullets for each explanation. No other sections. Under 200
words."""

# Fixed in code, not written by the model: a 7B model kept adding "interview locals".
FIELD_CHECKS = """
## Field checks (fixed list, for NGO or media partners only)

- Compare the baseline and recent image chips for new clearings, burn scars, pits or oil sheen.
- Check the site against the EOG VIIRS Nightfire known flare list.
- Check distance to pipelines, wellheads and flow stations.
- Visit only with a partner who has a safety plan. Do not record or publish informant identities or locations.
"""


def facts(row, chips):
    # Plain sentences, not raw columns: the model read night_share 1.0 as "no night fires".
    n = int(row["detections"])
    night = round(float(row["night_share"]) * n)
    lines = [
        f"location: latitude {row['lat']}, longitude {row['lon']}",
        f"flag kind: {row['kind']} ({row['label']})",
        f"{n} fire detections on {row['days_seen']} different days, first {row['first_seen']}, last {row['last_seen']}",
        f"{night} of {n} detections were at night and {n - night} were in daytime",
        f"highest fire radiative power: {row['max_frp']} MW",
        {"known_flare": "within 1 km of a flare site on the EOG known flare list (2023-2025)",
         "known_facility": "within 2 km of an oil/gas facility mapped in OpenStreetMap (refinery, terminal, gas plant or flow station)",
         }.get(row["kind"], "not within 1 km of any flare site on the EOG known flare list (2023-2025)"),
    ]
    if int(row.get("nearby_flags") or 0):
        lines.append(f"{row['nearby_flags']} other flagged cell(s) within 1 km: possibly the same site")
    pipe = row.get("pipeline_km", "no data")
    if pipe.startswith(">"):
        lines.append(f"no pipeline mapped in OpenStreetMap within {pipe[1:]} km (OSM is incomplete)")
    elif pipe != "no data":
        lines.append(f"nearest pipeline mapped in OpenStreetMap: {pipe} km away (OSM is incomplete)")
    lines += [f"image chip on file (not visible to you): {c.name}, NASA HLS 30 m, 4 km wide" for c in chips]
    lines.append("source: NASA FIRMS VIIRS NOAA-20 active fire detections, 375 m pixels")
    return "\n".join(lines)


BANNED = ("interview", "confirmed", "high likelihood", "illegal", "contact local", "community leader")


def warnings(text):
    """Banned phrases the model used anyway; small models do not follow every rule."""
    low = text.lower().replace("not confirmed", "").replace("unconfirmed", "")  # hedges are fine
    return [b for b in BANNED if b in low]


def status_line(review):
    """The report's review line; rewritten in place when a review changes."""
    if not review:
        return "Review status: **unreviewed draft**. Not for publication until a human reviewer signs off."
    return f"Review status: **{review['status']}** ({review['time_utc']}): {review['note']}"


def header(row, chips, warn, review=None):
    note = f"**Reviewer warning:** model used banned wording: {', '.join(warn)}. Fix before any use.\n\n" if warn else ""
    imgs = "\n".join(f"![{c.stem}](../chips/{c.parent.name}/{c.name})" for c in chips)
    # Summary and Evidence come straight from the data: the 7B model miscopied numbers.
    evidence = "\n".join(f"- {line.replace(' (not visible to you)', '')}" for line in facts(row, chips).splitlines())
    google = (f"Sharper imagery: [Google Maps satellite](https://www.google.com/maps/@?api=1&map_action=map"
              f"&basemap=satellite&zoom=18&center={row['lat']},{row['lon']}) · "
              f"[Google Earth](https://earth.google.com/web/@{row['lat']},{row['lon']},50a,1500d,35y,0h,0t,0r)\n\n")
    return (f"# DRAFT flag {row['lat']}, {row['lon']}\n\n" + google +
            f"{status_line(review)}\n"
            f"Generated {date.today()}. Summary and Evidence are written by code from the data; "
            f"Other explanations is written by a local model.\n\n"
            f"{note}{imgs}\n\n"
            f"## Summary\n\nSatellite fire data shows a {row['label']} at this location. "
            f"This is a lead for human review, not a finding.\n\n"
            f"## Evidence\n\n{evidence}\n\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--flags", type=Path)
    p.add_argument("--top", type=int, default=3)
    p.add_argument("--kind", default="recurring")
    p.add_argument("--model", default="qwen2.5:7b")
    a = p.parse_args()

    if not JARVIS.exists():
        sys.exit(f"OpenJarvis not installed at {JARVIS}")
    flags_csv = a.flags or max((HERE / "out").glob("flags-*.csv"), default=None)
    if not flags_csv:
        sys.exit("No flags CSV. Run flags.py first.")
    with open(flags_csv, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["kind"] == a.kind][: a.top]

    reviews = latest()
    out_dir = HERE / "out" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    for row in rows:
        key = f"{float(row['lat']):.5f}_{float(row['lon']):.5f}"
        path = out_dir / f"{key}.md"
        if path.exists():  # resume; delete out/reports to regenerate. Only the review line is refreshed.
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"^(Review )?[Ss]tatus: .*$", status_line(reviews.get(key)), text, count=1, flags=re.M)
            if "Sharper imagery:" not in text:  # reports written before the Google links existed
                title_and_links = "\n\n".join(header(row, [], []).split("\n\n")[:2])
                text = title_and_links + "\n\n" + text.split("\n\n", 1)[1]
            path.write_text(text, encoding="utf-8")
            print(f"{key}: exists, review status refreshed")
            continue
        chips = sorted((HERE / "out" / "chips" / key).glob("*.png"))
        prompt = f"{RULES}\n\nFlag facts:\n{facts(row, chips)}"
        try:
            res = subprocess.run(
                [str(JARVIS), "--quiet", "ask", "--agent", "", "-e", "ollama", "-m", a.model,
                 "--no-context", "--no-stream", "--temperature", "0.2", prompt],
                capture_output=True, text=True, encoding="utf-8", timeout=600,
            )
        except subprocess.TimeoutExpired:  # one hung model call must not stop the batch
            print(f"{key}: failed (model timed out after 600 s)")
            continue
        if res.returncode != 0:
            print(f"{key}: failed ({res.stderr.strip()[-200:]})")
            continue
        body = res.stdout.strip()
        warn = warnings(body)
        path.write_text(header(row, chips, warn, reviews.get(key)) + body + "\n" + FIELD_CHECKS, encoding="utf-8")
        print(f"{key}: written ({len(chips)} chips){' WARN ' + ','.join(warn) if warn else ''}")


if __name__ == "__main__":
    main()
