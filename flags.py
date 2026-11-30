"""Turn NASA FIRMS fire detections into candidate flags for human review.

Usage: python flags.py [--days 5] [--area world] [--source VIIRS_NOAA20_NRT]

--area is "world" or a bbox "west,south,east,north". The key comes from the
FIRMS_MAP_KEY environment variable or gods-eye-view/.env. Output goes to
out/flags-<date>.csv. Every label says "likely": nothing here is confirmed.
"""

import argparse
import csv
import io
import json
import math
import os
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
CELL_DEG = 0.01  # about 1.1 km at the equator
# shortcut: fixed grid cells, so one site on a cell edge can split in two; upgrade to DBSCAN if reviewers see duplicates.

FLARE_SITES = HERE / "data" / "annual_flare_site_records.csv"  # EOG MYC25Q4, CC BY-NC 4.0
FLARE_KM = 1.0
FLARE_SINCE = 2023
PIPELINES = HERE / "data" / "pipelines.json"  # from pipelines.py (OpenStreetMap, ODbL)
PIPE_CELL = 0.05  # grid cell for the segment index, about 5.5 km
PIPE_KM = 5.0  # report distances up to this; beyond is ">5"
FACILITIES = HERE / "data" / "facilities.json"  # from pipelines.py
FACILITY_KM = 2.0  # OSM gives one centre point per site; plants span a km or more

LABELS = {
    "known_flare": "likely known upstream gas flare (EOG flare-site list)",
    "known_facility": "likely heat from a mapped oil/gas facility (OpenStreetMap)",
    "persistent": "likely gas flare or industrial heat (not on EOG list)",
    "recurring": "likely repeated burning (refinery candidate)",
    "one_off": "likely one-off fire (bush burning?)",
}


def map_key():
    key = os.environ.get("FIRMS_MAP_KEY")
    for env in (HERE / ".env", HERE / "gods-eye-view" / ".env"):
        if not key and env.exists():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("FIRMS_MAP_KEY="):
                    key = line.split("=", 1)[1].strip().strip('"')
    if not key:
        sys.exit("FIRMS_MAP_KEY not set (env var, oju/.env or gods-eye-view/.env)")
    return key


def fetch(key, source, area, days):
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{source}/{area}/{days}"
    try:
        with urllib.request.urlopen(url, timeout=300) as res:
            text = res.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
    if not text.startswith("latitude"):
        # FIRMS reports errors as plain text; never print the URL, it holds the key.
        sys.exit(f"FIRMS error: {text[:200]}")
    return list(csv.DictReader(io.StringIO(text)))


def cluster(rows, days):
    """Group detections into grid cells and label each cell by how often it burned."""
    cells = defaultdict(list)
    for r in rows:
        if r.get("confidence", "").lower() in ("l", "low"):
            continue
        lat, lon = float(r["latitude"]), float(r["longitude"])
        cells[(math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG))].append(r)

    flags = []
    for dets in cells.values():
        n = len(dets)
        days_seen = len({d["acq_date"] for d in dets})
        night = sum(d.get("daynight") == "N" for d in dets) / n
        if days_seen >= max(2, math.ceil(0.7 * days)):
            kind = "persistent"
        elif days_seen >= 2:
            kind = "recurring"
        else:
            kind = "one_off"
        flags.append({
            "lat": round(sum(float(d["latitude"]) for d in dets) / n, 5),
            "lon": round(sum(float(d["longitude"]) for d in dets) / n, 5),
            "kind": kind,
            "label": LABELS[kind],
            "detections": n,
            "days_seen": days_seen,
            "night_share": round(night, 2),
            "max_frp": max(float(d.get("frp") or 0) for d in dets),
            "first_seen": min(d["acq_date"] for d in dets),
            "last_seen": max(d["acq_date"] for d in dets),
            "status": "unreviewed",
        })
    flags.sort(key=sort_key)
    return flags


def sort_key(f):
    order = {"recurring": 0, "persistent": 1, "one_off": 2, "known_facility": 3, "known_flare": 4}
    return (order[f["kind"]], -f["days_seen"], -f["detections"])


def load_flare_sites(path, since=FLARE_SINCE):
    """Grid index of EOG flare sites detected in or after `since`."""
    index = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if int(r["year"]) >= since and int(r["n_det"] or 0) > 0:
                lat, lon = float(r["lat"]), float(r["lon"])
                index[(math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG))].append((lat, lon))
    return index


def mark_known_flares(flags, index, km=FLARE_KM, kind="known_flare"):
    """Relabel flags within `km` of a known flare site as known_flare."""
    reach = math.ceil(km / 111 / CELL_DEG)
    for f in flags:
        ci, cj = math.floor(f["lat"] / CELL_DEG), math.floor(f["lon"] / CELL_DEG)
        coslat = math.cos(math.radians(f["lat"]))
        for di in range(-reach, reach + 1):
            for dj in range(-reach, reach + 1):
                for lat, lon in index.get((ci + di, cj + dj), ()):
                    # equirectangular distance is accurate enough at 1 km
                    if 111.2 * math.hypot(lat - f["lat"], (lon - f["lon"]) * coslat) <= km:
                        f["kind"], f["label"] = kind, LABELS[kind]
    flags.sort(key=sort_key)
    return flags


def add_nearby(flags, km=1.0):
    """nearby_flags: other flagged cells within `km` (the same site can straddle cell edges).
    Not merged: merging chains a bush fire that moves daily into one fake "recurring" site."""
    grid = defaultdict(list)
    for f in flags:
        grid[(math.floor(f["lat"] / CELL_DEG), math.floor(f["lon"] / CELL_DEG))].append(f)
    reach = math.ceil(km / 111 / CELL_DEG)
    for f in flags:
        ci, cj = math.floor(f["lat"] / CELL_DEG), math.floor(f["lon"] / CELL_DEG)
        coslat = math.cos(math.radians(f["lat"]))
        f["nearby_flags"] = sum(
            1 for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1)
            for g in grid.get((ci + di, cj + dj), ())
            if g is not f and 111.2 * math.hypot(g["lat"] - f["lat"], (g["lon"] - f["lon"]) * coslat) <= km)
    return flags


def load_pipelines(path):
    """(area, grid index of pipeline segments) from data/pipelines.json."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    index = defaultdict(list)
    for line in data["lines"]:
        for a, b in zip(line["coords"], line["coords"][1:]):
            for i in range(math.floor(min(a[0], b[0]) / PIPE_CELL), math.floor(max(a[0], b[0]) / PIPE_CELL) + 1):
                for j in range(math.floor(min(a[1], b[1]) / PIPE_CELL), math.floor(max(a[1], b[1]) / PIPE_CELL) + 1):
                    index[(i, j)].append((a, b))
    return data["area"], index


def segment_km(lat, lon, a, b):
    """Distance in km from a point to segment a-b (local flat projection)."""
    k = 111.32
    c = math.cos(math.radians(lat))
    ax, ay = (a[1] - lon) * k * c, (a[0] - lat) * k
    bx, by = (b[1] - lon) * k * c, (b[0] - lat) * k
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)


def add_pipeline_km(flags, area, index, km=PIPE_KM):
    """Set pipeline_km: distance to the nearest mapped pipeline, ">5", or "no data" outside the area."""
    w, s, e, n = area
    reach = math.ceil(km / 111 / PIPE_CELL)
    for f in flags:
        if not (s <= f["lat"] <= n and w <= f["lon"] <= e):
            f["pipeline_km"] = "no data"
            continue
        ci, cj = math.floor(f["lat"] / PIPE_CELL), math.floor(f["lon"] / PIPE_CELL)
        best = min((segment_km(f["lat"], f["lon"], a, b)
                    for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1)
                    for a, b in index.get((ci + di, cj + dj), ())), default=math.inf)
        f["pipeline_km"] = round(best, 2) if best <= km else f">{km:g}"
    return flags


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=5, choices=range(1, 6))  # FIRMS area API max is 5
    p.add_argument("--area", default="world")
    p.add_argument("--source", default="VIIRS_NOAA20_NRT")
    a = p.parse_args()

    rows = fetch(map_key(), a.source, a.area, a.days)
    flags = cluster(rows, a.days)
    if FLARE_SITES.exists():
        mark_known_flares(flags, load_flare_sites(FLARE_SITES))
    if FACILITIES.exists():  # after flares: a fire at a mapped facility is labelled by the facility
        sites = json.loads(FACILITIES.read_text(encoding="utf-8"))["sites"]
        index = defaultdict(list)
        for s in sites:
            index[(math.floor(s["lat"] / CELL_DEG), math.floor(s["lon"] / CELL_DEG))].append((s["lat"], s["lon"]))
        mark_known_flares(flags, index, km=FACILITY_KM, kind="known_facility")
    else:
        print(f"warning: {FLARE_SITES} missing, known flares not filtered (see CLAUDE.md)")
    add_nearby(flags)
    if PIPELINES.exists():
        add_pipeline_km(flags, *load_pipelines(PIPELINES))
    else:
        print(f"warning: {PIPELINES} missing, no pipeline distances (run pipelines.py)")
    out = HERE / "out" / f"flags-{date.today()}.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(flags[0]) if flags else ["lat"])
        w.writeheader()
        w.writerows(flags)
    counts = {k: sum(f["kind"] == k for f in flags) for k in LABELS}
    print(f"{len(rows)} detections -> {len(flags)} cells {counts} -> {out}")


if __name__ == "__main__":
    main()
