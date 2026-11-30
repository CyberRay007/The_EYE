"""Write out/map.html: flags, oil/gas facilities, wells and pipelines on one map.

Usage: python map.py   then open out/map.html in a browser.

Local only: it holds flag locations, so never publish it. Loads Leaflet from
unpkg and background tiles from Esri (satellite) or CARTO (streets); the
data stays in the file.
"""

import csv
import json
from pathlib import Path
from xml.sax.saxutils import escape

KML_OUT = Path(__file__).parent / "out" / "flags.kml"  # for Google Earth web: Projects > Open > Import KML file


def kml(flags, colours):
    """KML placemarks for flags, one style per kind (KML colours are aabbggrr)."""
    styles = "".join(
        f'<Style id="{k}"><IconStyle><color>ff{c[5:7]}{c[3:5]}{c[1:3]}</color><scale>{1.2 if k == "recurring" else 0.8}'
        f'</scale><Icon><href>http://maps.google.com/mapfiles/kml/shapes/shaded_dot.png</href></Icon></IconStyle></Style>'
        for k, c in colours.items())
    marks = "".join(
        f'<Placemark><name>{escape(f["kind"])}</name><styleUrl>#{escape(f["kind"])}</styleUrl>'
        f'<description>{escape(f["label"])}; {escape(str(f["detections"]))} detections on {escape(str(f["days_seen"]))} days; '
        f'pipeline {escape(str(f.get("pipeline_km", "")))} km. Unreviewed lead, not a finding.</description>'
        f'<Point><coordinates>{float(f["lon"])},{float(f["lat"])},0</coordinates></Point></Placemark>'
        for f in flags)
    return ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            f'<name>Oju flags (unreviewed)</name>{styles}{marks}</Document></kml>')

HERE = Path(__file__).parent
OUT = HERE / "out" / "map.html"
COLOURS = {"recurring": "#d62728", "persistent": "#ff7f0e", "one_off": "#e6c229",
           "known_flare": "#9467bd", "known_facility": "#1f77b4"}

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Oju map</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#map{height:100%;margin:0} .legend{background:#fff;padding:6px 8px;font:13px sans-serif;line-height:18px}
.legend i{display:inline-block;width:12px;height:12px;border-radius:6px;margin-right:6px;vertical-align:middle}</style>
</head><body><div id="map"></div><script>
const D = __DATA__;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const map = L.map("map");
// tile.openstreetmap.org blocks pages opened from disk (no Referer), so use providers that allow it.
const satellite = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
  {maxZoom: 19, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics"}).addTo(map);
const streets = L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png",
  {maxZoom: 19, attribution: "&copy; OpenStreetMap contributors &copy; CARTO"});
const pipes = L.layerGroup(D.pipelines.map(c => L.polyline(c, {color: "#555", weight: 1.5, opacity: 0.7})));
const facs = L.layerGroup(D.facilities.map(f => L.marker([f.lat, f.lon]).bindPopup(
  "<b>" + esc(f.tags.name || "(unnamed facility)") + "</b><br>" + esc(f.tags.industrial || f.tags.man_made || "") +
  " " + esc(f.tags.product || "") + "<br>" + esc(f.tags.operator || ""))));
const wells = L.layerGroup(D.wells.map(w => L.circleMarker([w.lat, w.lon], {radius: 4, color: "#000", weight: 1,
  fillColor: "#000", fillOpacity: 0.8}).bindPopup("Well: " + esc(w.name || "(unnamed)"))));
const flags = L.layerGroup(D.flags.map(f => L.circleMarker([f.lat, f.lon], {radius: f.kind === "recurring" ? 8 : 5,
  color: D.colours[f.kind], fillColor: D.colours[f.kind], fillOpacity: 0.8}).bindPopup(
  "<b>" + esc(f.kind) + "</b> " + esc(f.lat) + ", " + esc(f.lon) + "<br>" + esc(f.label) +
  "<br>" + esc(f.detections) + " detections on " + esc(f.days_seen) + " days; pipeline " + esc(f.pipeline_km) + " km" +
  (f.report ? '<br><a href="' + esc(f.report) + '">open draft report</a>' : "") +
  // Opens Google's own viewer; Google's terms forbid loading its tiles into this map.
  '<br><a target="_blank" href="https://www.google.com/maps/@?api=1&map_action=map&basemap=satellite&zoom=18&center=' +
  encodeURIComponent(f.lat + "," + f.lon) + '">Google Maps satellite</a> · ' +
  '<a target="_blank" href="https://earth.google.com/web/@' + encodeURIComponent(f.lat + "," + f.lon) +
  ',50a,1500d,35y,0h,0t,0r">Google Earth</a>')));
[pipes, facs, wells, flags].forEach(g => g.addTo(map));
L.control.layers({"Satellite (Esri)": satellite, "Streets (CARTO)": streets}, {"Flags": flags, "Oil/gas facilities": facs, "Wells": wells, "Pipelines": pipes}).addTo(map);
const legend = L.control({position: "bottomright"});
legend.onAdd = () => { const d = L.DomUtil.create("div", "legend");
  d.innerHTML = Object.entries(D.colours).map(([k, c]) => '<i style="background:' + c + '"></i>' + k).join("<br>") +
    '<br><i style="background:#000"></i>well<br>blue pin = facility<br><span style="color:#555">grey line = pipeline</span>';
  return d; };
legend.addTo(map);
const pts = D.flags.map(f => [f.lat, f.lon]);
pts.length ? map.fitBounds(pts, {padding: [30, 30]}) : map.setView([5.0, 6.5], 8);
</script></body></html>"""


def main():
    flags_csv = max((HERE / "out").glob("flags-*.csv"), default=None)
    flags = []
    if flags_csv:
        with open(flags_csv, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                key = f"{float(r['lat']):.5f}_{float(r['lon']):.5f}"
                r["report"] = f"reports/{key}.md" if (HERE / "out" / "reports" / f"{key}.md").exists() else ""
                flags.append(r)
    fac_path, pipe_path = HERE / "data" / "facilities.json", HERE / "data" / "pipelines.json"
    fac = json.loads(fac_path.read_text(encoding="utf-8")) if fac_path.exists() else {}
    pipes = json.loads(pipe_path.read_text(encoding="utf-8"))["lines"] if pipe_path.exists() else []
    data = {"flags": flags, "facilities": fac.get("sites", []), "wells": fac.get("wells", []),
            "pipelines": [p["coords"] for p in pipes], "colours": COLOURS}
    OUT.parent.mkdir(exist_ok=True)
    # "</" escaped so OSM names can never close the <script> tag
    OUT.write_text(PAGE.replace("__DATA__", json.dumps(data).replace("</", "<\\/")), encoding="utf-8")
    KML_OUT.write_text(kml(flags, COLOURS), encoding="utf-8")
    print(f"{len(flags)} flags, {len(data['facilities'])} facilities, {len(data['wells'])} wells, "
          f"{len(pipes)} pipelines -> {OUT}")


if __name__ == "__main__":
    main()
