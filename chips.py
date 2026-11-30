"""Fetch before/after satellite image chips for the top flags.

Usage: python chips.py [--flags out/flags-<date>.csv] [--top 10] [--kind recurring]

Imagery is NASA HLS (Sentinel-2 and Landsat 8/9 harmonised, 30 m), keyless,
via the CMR catalog and Worldview Snapshots, the same sources God's Eye uses.
Chips go to out/chips/<lat>_<lon>/{baseline,recent}_<date>_<product>.png.
Attribution: "Contains modified Copernicus Sentinel data [year]" and NASA HLS.
"""

import argparse
import csv
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).parent
CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
WVS = "https://wvs.earthdata.nasa.gov/api/v1/snapshot"
PRODUCTS = {  # CMR collection, GIBS layer (from gods-eye-view recentImagery/model.js)
    "S30": ("C2021957295-LPCLOUD", "HLS_S30_Nadir_BRDF_Adjusted_Reflectance"),
    "L30": ("C2021957657-LPCLOUD", "HLS_L30_Nadir_BRDF_Adjusted_Reflectance"),
}
HALF_DEG = 0.018  # chip half-width, about 2 km each way
PROBE_DEG = 0.009  # 1 km half-width probe used to judge cloud at the flag itself
CDSE_TOKEN = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
CDSE_PROCESS = "https://sh.dataspace.copernicus.eu/process/v1"
TRUE_COLOUR = """//VERSION=3
function setup() { return { input: ["B02", "B03", "B04"], output: { bands: 3 } }; }
function evaluatePixel(s) { return [2.5 * s.B04, 2.5 * s.B03, 2.5 * s.B02]; }"""
RADAR = """//VERSION=3
function setup() { return { input: ["VV"], output: { bands: 1 } }; }
function evaluatePixel(s) { return [(10 * Math.log(s.VV) / Math.LN10 + 25) / 25]; }"""  # VV dB, -25..0 to black..white
TRY = 3  # least-cloudy-tile passes to probe per window


def get(url, timeout=120):
    for attempt in (1, 2):  # CMR is sometimes slow; one retry
        try:
            with urllib.request.urlopen(url, timeout=timeout) as res:
                return res.read()
        except (TimeoutError, urllib.error.HTTPError) as err:
            if attempt == 2 or getattr(err, "code", 500) < 500:
                raise


def passes(lat, lon, start, end):
    """All (day, product, cloud %) passes over a point between two dates."""
    out = []
    for product, (collection, _) in PRODUCTS.items():
        q = urllib.parse.urlencode({
            "collection_concept_id": collection,
            "bounding_box": f"{lon},{lat},{lon},{lat}",
            "temporal": f"{start}T00:00:00Z,{end}T23:59:59Z",
            "page_size": 200,
        })
        for item in json.loads(get(f"{CMR}?{q}"))["items"]:
            u = item["umm"]
            attrs = {a["Name"]: a["Values"][0] for a in u.get("AdditionalAttributes", [])}
            cloud = attrs.get("CLOUD_COVERAGE")
            if cloud is not None:
                day = u["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"][:10]
                out.append((day, product, float(cloud)))
    return out


def ranked(found, start, end):
    """Passes in [start, end], least tile cloud first; newest wins a tie."""
    inside = {(p[0], p[1]): p for p in found if start <= p[0] <= end}  # S30/L30 tiles overlap: one per day+product
    return sorted(inside.values(), key=lambda p: (p[2], [-ord(c) for c in p[0]]))


def clearest(found, start, end):
    """Least cloudy pass in [start, end]; newest wins a tie. None if nothing."""
    return next(iter(ranked(found, start, end)), None)


def rgba_rows(png):
    """Decode an 8-bit, non-interlaced RGB/RGBA PNG (what Worldview returns) into rows of bytes."""
    pos, idat = 8, b""
    while pos < len(png):
        n = int.from_bytes(png[pos:pos + 4], "big")
        kind, body = png[pos + 4:pos + 8], png[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            w, h, depth, ctype, interlace = (int.from_bytes(body[0:4], "big"), int.from_bytes(body[4:8], "big"),
                                             body[8], body[9], body[12])
        elif kind == b"IDAT":
            idat += body
    if depth != 8 or ctype not in (2, 6) or interlace:
        raise ValueError(f"unsupported PNG: depth {depth} colour type {ctype}")
    bpp = 3 if ctype == 2 else 4
    raw, stride, prev, rows, i = zlib.decompress(idat), w * bpp, bytearray(w * bpp), [], 0
    for _ in range(h):
        f, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b, c = prev[x], (prev[x - bpp] if x >= bpp else 0)
            if f == 1:
                line[x] = (line[x] + a) & 255
            elif f == 2:
                line[x] = (line[x] + b) & 255
            elif f == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    return rows, bpp


def clear_share(png):
    """Share of pixels that have data and are not cloud-white."""
    rows, bpp = rgba_rows(png)
    total = good = 0
    for line in rows:
        for x in range(0, len(line), bpp):
            r, g, b = line[x:x + 3]
            alpha = line[x + 3] if bpp == 4 else 255
            total += 1
            # shortcut: cloud = bright and grey (min channel > 170); haze and cloud shadow pass as clear.
            good += alpha > 0 and (r or g or b) and min(r, g, b) <= 170
    return good / total if total else 0.0


def snapshot(lat, lon, day, product, half, size):
    s, w, n, e = lat - half, lon - half, lat + half, lon + half
    q = (f"REQUEST=GetSnapshot&LAYERS={PRODUCTS[product][1]}&CRS=EPSG:4326&TIME={day}"
         f"&BBOX={s:.5f},{w:.5f},{n:.5f},{e:.5f}&WIDTH={size}&HEIGHT={size}&FORMAT=image/png")
    data = get(f"{WVS}?{q}")
    if not data.startswith(b"\x89PNG"):
        # Worldview answers errors with HTTP 200 and XML.
        raise RuntimeError(data[:200].decode("utf-8", "replace"))
    return data


def env(name):
    """A value from the environment or oju/.env; None if unset. Never printed."""
    if os.environ.get(name):
        return os.environ[name]
    path = HERE / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"') or None
    return None


def cdse_token():
    """Sentinel Hub token from a CDSE OAuth client, or None when no client is set up."""
    cid, secret = env("CDSE_CLIENT_ID"), env("CDSE_CLIENT_SECRET")
    if not (cid and secret):
        return None
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid,
                                   "client_secret": secret}).encode()
    with urllib.request.urlopen(urllib.request.Request(CDSE_TOKEN, data=body), timeout=60) as res:
        return json.loads(res.read())["access_token"]


def cdse_chip(token, lat, lon, start, end, radar=False):
    """10 m PNG in [start, end]: Sentinel-2 true colour (least-cloudy tile), or with
    radar=True the most recent Sentinel-1 VV backscatter, which sees through cloud."""
    time = {"from": f"{start}T00:00:00Z", "to": f"{end}T23:59:59Z"}
    data = ({"type": "sentinel-1-grd", "dataFilter": {"timeRange": time, "acquisitionMode": "IW",
                                                      "mosaickingOrder": "mostRecent"}} if radar else
            {"type": "sentinel-2-l2a", "dataFilter": {"timeRange": time, "mosaickingOrder": "leastCC"}})
    req = {
        "input": {
            "bounds": {"properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"},
                       "bbox": [lon - HALF_DEG, lat - HALF_DEG, lon + HALF_DEG, lat + HALF_DEG]},
            "data": [data],
        },
        "output": {"width": 512, "height": 512,
                   "responses": [{"identifier": "default", "format": {"type": "image/png"}}]},
        "evalscript": RADAR if radar else TRUE_COLOUR,
    }
    r = urllib.request.Request(CDSE_PROCESS, data=json.dumps(req).encode(), headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as res:
        data = res.read()
    if not data.startswith(b"\x89PNG"):
        raise RuntimeError(data[:200].decode("utf-8", "replace"))
    return data


def best_at_flag(lat, lon, options):
    """Of a few passes, the one with the most clear pixels within 1 km of the flag."""
    scored = []
    for day, product, cloud in options:
        try:
            scored.append((clear_share(snapshot(lat, lon, day, product, PROBE_DEG, 16)), -cloud, day, product))
        except Exception:
            continue  # a failed probe just drops that pass
    return max(scored, default=None)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--flags", type=Path)
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--kind", default="recurring")
    a = p.parse_args()

    flags_csv = a.flags or max((HERE / "out").glob("flags-*.csv"), default=None)
    if not flags_csv:
        sys.exit("No flags CSV. Run flags.py first.")
    with open(flags_csv, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["kind"] == a.kind][: a.top]

    today = date.today()
    token = cdse_token()  # one token per run; CDSE rate-limits token requests
    print("Copernicus 10 m chips: " + ("on" if token else "off (set CDSE_CLIENT_ID and CDSE_CLIENT_SECRET in .env)"))
    for r in rows:
        lat, lon = float(r["lat"]), float(r["lon"])
        first = date.fromisoformat(r["first_seen"])
        # "recent" can predate first_seen: HLS passes are sparse, so it is not a true "after".
        windows = {
            "baseline": (first - timedelta(days=120), first - timedelta(days=30)),
            "recent": (first - timedelta(days=30), today),
        }
        try:
            found = passes(lat, lon, windows["baseline"][0].isoformat(), today.isoformat())
        except Exception as err:  # one flag's catalog failure must not stop the batch
            print(f"{lat:.5f},{lon:.5f}  catalog failed ({err})")
            continue
        folder = HERE / "out" / "chips" / f"{lat:.5f}_{lon:.5f}"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.png"):  # stale chips from an earlier run would end up in the report
            old.unlink()
        notes = []
        for name, (start, end) in windows.items():
            best = best_at_flag(lat, lon, ranked(found, start.isoformat(), end.isoformat())[:TRY])
            if not best:
                notes.append(f"{name}: no pass")
                continue
            clear, neg_cloud, day, product = best
            try:
                data = snapshot(lat, lon, day, product, HALF_DEG, 512)
                (folder / f"{name}_{day}_{product}.png").write_bytes(data)
                notes.append(f"{name}: {day} {product} tile cloud {-neg_cloud:.0f}%, clear at flag {clear:.0%}")
            except Exception as err:  # one bad chip must not stop the batch
                notes.append(f"{name}: failed ({err})")
            if token:
                # An S30 day is a Sentinel-2 pass already probed clear at the flag; reuse it.
                # Otherwise leastCC, which ranks by whole-tile cloud and can be cloudy at the flag.
                lo, hi = (day, day) if product == "S30" else (start.isoformat(), end.isoformat())
                try:
                    data = cdse_chip(token, lat, lon, lo, hi)
                    (folder / f"{name}10m_{lo}{'' if lo == hi else '_' + hi}_S2L2A.png").write_bytes(data)
                    notes.append(f"{name}10m: ok ({'same day' if lo == hi else 'least cloudy tile'})")
                except Exception as err:
                    notes.append(f"{name}10m: failed ({err})")
        if token:  # radar for the recent window only: cloud-proof view of the site now
            start, end = windows["recent"]
            try:
                data = cdse_chip(token, lat, lon, start.isoformat(), end.isoformat(), radar=True)
                (folder / f"recent_radar_{start}_{end}_S1.png").write_bytes(data)
                notes.append("radar: ok")
            except Exception as err:
                notes.append(f"radar: failed ({err})")
        print(f"{lat:.5f},{lon:.5f}  " + "; ".join(notes))


if __name__ == "__main__":
    main()
