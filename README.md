# Oju

Oju (Yoruba: "eye") is an open-source satellite monitoring toolkit. It turns
free satellite fire data into **likely** sites of illegal oil refining, oil
spills, gas flaring and mining, and drafts a one-page evidence note for each
site, for a person to review.

It works anywhere in the world. The first pilot region is the Niger Delta.

> **Status: early prototype.** No flag has been checked on the ground yet.
> Every output is a lead for human review, never a finding.

## Rules for using Oju

These rules are part of the project, not a suggestion.

1. **"Likely", never "confirmed".** Nothing Oju produces proves anything
   without field verification.
2. **Human review before anything is published.** Every report is marked as
   an unreviewed draft.
3. **Never name a person, company or community as responsible** based on
   Oju output alone.
4. **Safety first.** Oil theft and illegal mining networks can be violent.
   Work through established NGOs or media partners with a safety plan. Never
   record or publish informant identities or locations.
5. **Expect false positives.** Bush burning, farm clearing and legal gas
   flaring all look like fires from space.

## How it works

```
flags.py      NASA FIRMS fire detections  ->  ~1 km sites, labelled
                                               known_flare / persistent /
                                               recurring / one_off
              + EOG known flare sites         (legal flares filtered out)
              + OpenStreetMap oil/gas facilities (refineries, terminals, gas plants)
              + OpenStreetMap pipelines       (distance to nearest pipeline)
chips.py      before/after satellite images per site
                30 m NASA HLS (keyless) + optional 10 m Copernicus Sentinel-2
                + optional Sentinel-1 radar (sees through cloud)
report.py     one-page draft report per site (local model, nothing sent to a cloud)
review.py     human review decisions per site, shown in each report
```

| Label | Meaning |
|---|---|
| `known_flare` | Within 1 km of a known upstream gas flare site. Likely legal flaring. |
| `known_facility` | Within 2 km of an oil/gas facility mapped in OpenStreetMap. Likely legal industrial heat. Wells are not counted. |
| `persistent` | Burned on 4+ of the last 5 days, not on the flare list. |
| `recurring` | Burned on 2-3 of the last 5 days. Possible refinery; reviewed first. |
| `one_off` | Burned on 1 day. Likely bush burning or farm clearing. |

Each site also gets `nearby_flags` (other flagged cells within 1 km, which
may be the same site) and `pipeline_km` (distance to the nearest pipeline
mapped in OpenStreetMap).

In reports, the summary and evidence (all numbers) are written by code from
the data. The local model writes only the "other explanations" section, and
a word check flags banned wording such as "confirmed".

## Setup

Requirements: Python 3.11+ (standard library only). Optional: Ollama and
OpenJarvis for reports.

1. **NASA FIRMS key** (free): request a MAP_KEY at
   <https://firms.modaps.eosdis.nasa.gov/api/map_key/>.
2. Create `.env` in this folder (it is git-ignored):

   ```
   FIRMS_MAP_KEY=your_key
   # optional, for 10 m images:
   CDSE_CLIENT_ID=your_client_id
   CDSE_CLIENT_SECRET=your_client_secret
   ```

   The Copernicus values come from an OAuth client you create at
   <https://shapps.dataspace.copernicus.eu/dashboard/#/account/settings>
   (User Settings > OAuth clients). A username and password do not work for
   the image API.
3. **Known flare sites:** download `annual_flare_site_records.csv` from the
   EOG MYC25Q4 catalog (<https://doi.org/10.5281/zenodo.23091822>) into
   `data/`. Without it, flares are not filtered.
4. **Pipelines and facilities:** run `python pipelines.py --area W,S,E,N`
   once for your region.
5. **Reports (optional):** install [Ollama](https://ollama.com) and pull a
   model (`ollama pull qwen2.5:7b`). Clone
   [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) into `OpenJarvis/`
   and install it with `uv venv` and `uv pip install -e .`.

## Usage

```
python flags.py --area 5.0,4.2,7.6,6.5   # west,south,east,north; or --area world
python chips.py --top 10                  # images for the top 10 recurring sites
python report.py --top 10                 # draft reports
python review.py <lat_lon> rejected "legal flow station"   # record a human decision
python review.py --list
python review.py --summary                # field hit rate: likely / (likely + not)
python -m unittest test_flags test_chips test_report test_review
```

Review statuses: `unreviewed`, `rejected`, `needs_field_check`,
`field_verified_likely`, `field_verified_not`. Decisions are appended to
`data/reviews.csv` (git-ignored, because it holds locations). Running
`report.py` again updates the review line in existing reports without
calling the model.

Outputs go to `out/` (git-ignored): `flags-<date>.csv`, `chips/<lat>_<lon>/`
and `reports/<lat>_<lon>.md`.

## Known limits

- FIRMS fire pixels are 375 m. Small, short fires are missed, and cloud
  hides fires.
- The flare list excludes refineries and LNG plants, so a legal facility
  there can show up as `recurring`. A refinery next to a legal flare can be
  hidden as `known_flare`.
- OpenStreetMap pipeline coverage is incomplete. "No pipeline mapped" does
  not mean no pipeline.
- Cloud is judged on a small image around each site. Haze and cloud shadow
  pass as clear.
- Small local models make factual mistakes in their text. Review everything.

## Data sources and credits

Oju does not include any data. Each source has its own terms; check them
before you use the outputs.

| Source | Use | Terms |
|---|---|---|
| NASA FIRMS (VIIRS NOAA-20) | Fire detections | Free; credit NASA FIRMS. |
| NASA HLS via CMR and Worldview Snapshots | 30 m images | Free; credit NASA. HLS S30 contains modified Copernicus Sentinel data. |
| Copernicus Sentinel-2 L2A via CDSE | 10 m images | Free and open; credit "Contains modified Copernicus Sentinel data [year]". |
| EOG MYC25Q4 flare-site catalog | Known flares | **CC BY-NC 4.0: non-commercial use only.** |
| OpenStreetMap | Pipelines | ODbL; credit "© OpenStreetMap contributors". |

## Licence

Oju's code is licensed under the GNU Affero General Public License v3.0
(AGPL-3.0); see [LICENSE](LICENSE). If you run a modified version of Oju as a
network service, you must offer its source code to that service's users.
