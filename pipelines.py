"""Download OpenStreetMap pipeline routes for an area.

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
SERVERS = [  # public Overpass instances; tried in order
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
KEEP_TAGS = ("substance", "operator", "name", "location", "usage")


def fetch(area):
    w, s, e, n = area
    query = f'[out:json][timeout:170];way["man_made"="pipeline"]({s},{w},{n},{e});out tags geom;'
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


if __name__ == "__main__":
    main()
