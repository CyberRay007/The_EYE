"""Download OpenStreetMap pipeline routes and oil/gas facilities for an area.

Also writes data/facilities.json (refineries, terminals, gas plants; not wells)
so flags.py can mark fires at mapped legal facilities.

Usage: python pipelines.py [--area W,S,E,N]   (default: Niger Delta pilot box)

Writes data/pipelines.json: a list of polylines [[lat, lon], ...] with tags.
flags.py reads it to add each flag's distance to the nearest mapped pipeline.
OSM pipeline coverage is incomplete: a missing pipeline is not proof of none.
Data (c) OpenStreetMap contributors, ODbL.
"""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
OUT = HERE / "data" / "pipelines.json"
FACILITIES = HERE / "data" / "facilities.json"  # refineries, terminals, gas plants
SERVERS = [  # public Overpass instances; tried in order
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
KEEP_TAGS = ("substance", "operator", "name", "location", "usage")


def facility_query(s, w, n, e):
    b = f"({s},{w},{n},{e})"
    return ('[out:json][timeout:170];('
            f'nwr["industrial"~"refinery|oil|gas|lng|petroleum|terminal",i]{b};'
            f'nwr["man_made"="works"]["product"~"oil|gas|petroleum|lng",i]{b};);out tags center;')
    # Wells left out on purpose: illegal refining clusters near wellheads, and well flares are on the EOG list.


def is_oil_gas(tags):
    """OSM "oil" also matches palm-oil mills and food plants; drop those."""
    text = f"{tags.get('product', '')} {tags.get('name', '')}".lower()
    return not any(word in text for word in ("palm", "mill", "food", "indomie"))


def fetch(area, query=None):
    w, s, e, n = area
    query = query or f'[out:json][timeout:170];way["man_made"="pipeline"]({s},{w},{n},{e});out tags geom;'
    body = urllib.parse.urlencode({"data": query}).encode()
    errors = []
    for url in SERVERS:
        req = urllib.request.Request(url, data=body, headers={"User-Agent": "oju-pipeline-fetch/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=200) as res:
                return json.loads(res.read())["elements"]
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as err:
            errors.append(f"{url.split('/')[2]}: {err}")
    sys.exit("All Overpass servers failed (they are often busy; retry later):\n" + "\n".join(errors))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--area", default="5.0,4.2,7.6,6.5")
    a = p.parse_args()
    area = [float(x) for x in a.area.split(",")]

    lines = [
        {"coords": [[pt["lat"], pt["lon"]] for pt in el["geometry"]],
         "tags": {k: v for k, v in el.get("tags", {}).items() if k in KEEP_TAGS}}
        for el in fetch(area) if el.get("geometry")
    ]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"area": area, "lines": lines}), encoding="utf-8")
    print(f"{len(lines)} pipeline ways -> {OUT}")

    w, s, e, n = area
    sites = []
    for el in fetch(area, facility_query(s, w, n, e)):
        tags = el.get("tags", {})
        c = el.get("center") or {"lat": el.get("lat"), "lon": el.get("lon")}
        if c["lat"] is not None and is_oil_gas(tags):
            sites.append({"lat": c["lat"], "lon": c["lon"],
                          "tags": {k: tags[k] for k in ("name", "industrial", "man_made", "product", "operator") if k in tags}})
    # Wells: for the map only; flags.py reads "sites" and does not treat wells as legal heat.
    wells = [{"lat": (el.get("center") or el)["lat"], "lon": (el.get("center") or el)["lon"],
              "name": el.get("tags", {}).get("name", "")}
             for el in fetch(area, f'[out:json][timeout:170];nwr["man_made"~"petroleum_well|oil_well"]'
                                   f'({s},{w},{n},{e});out tags center;')]
    FACILITIES.write_text(json.dumps({"area": area, "sites": sites, "wells": wells}), encoding="utf-8")
    print(f"{len(sites)} oil/gas facilities, {len(wells)} wells -> {FACILITIES}")


if __name__ == "__main__":
    main()
