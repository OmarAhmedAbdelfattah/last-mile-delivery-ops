# Last-mile delivery operations

**Business question.** On real delivery routes, how many stops does a driver handle and how long does each take?
Where do deliveries fail? How efficient are the driven sequences? What makes some stops take much longer than
others?

![Overview](docs/images/overview.png)

## Background

Delivery time is something I analyse a lot in F&B: what it does to repeat orders, and where the minutes go.
Amazon's last-mile research data is the most detailed public delivery dataset I know of, with real routes, stops,
packages and the sequence drivers actually drove. I used it to split route time into driving and time at the door,
and to find where deliveries fail.

## Data

**Amazon Last Mile Routing Research Challenge (2021)**, public S3 bucket `s3://amazon-last-mile-challenges/almrrc2021/`,
read with unsigned `boto3` requests. Licence: **CC BY-NC 4.0** (`License.txt` in the bucket, copied to `data/raw/`).
Non-commercial use only; this project is a non-commercial portfolio analysis.

**Documented subset** (`src/lastmile/data.py`). The full training set is about 2.3 GB, almost all of it travel-time matrices, and downloads through this machine's network ran at about 40 kB/s. So:

| Taken | How |
|---|---|
| Routes | the first 5,000,000 bytes of `route_data.json` (routes are stored in route-id order), cut at the last complete route: **389 routes** |
| Packages | byte-range reads of `package_data.json` until every one of those routes was complete (about 28 MB) |
| Actual sequences | `actual_sequences.json`, filtered to those routes |
| Travel times | **not downloaded** (1.8 GB). Distances are great-circle; travel time is *estimated* at 24 km/h with a 1.35 road factor |

The subset covers 17 delivery stations (Los Angeles, Seattle, Boston, Chicago and Austin), 19 July to 26 August 2018: 56,751 stops and 93,386 packages. Route-id order is effectively random, so the subset is not biased toward a station or date. Route quality scores are 177 High, 207 Medium and 5 Low.

## Approach

- **Stops and time per stop** (`src/lastmile/marts.py`): packages, planned service seconds and parcel volume per stop. Estimated minutes per stop combine planned service time with estimated travel.
- **Sequence deviation** (`src/lastmile/metrics.py`): straight-line length of the driven sequence against a greedy nearest-neighbour tour from the station. The greedy tour ignores roads and customer constraints, so it is a yardstick, not an optimum. **Excess zone switches** count re-entries into a zone the route already served.
- **Failures:** packages with status attempted or rejected, by station, zone and zone prefix (`sql/02_failed_by_zone.sql`). Single zones hold a median of 12 packages, too few to rank, so they are pooled by prefix.
- **Lateness against time windows (estimated):** arrival = departure + estimated travel + planned service at earlier stops, compared with each package's window. It is labelled as an estimate everywhere, because the data has no actual arrival times.
- **Drivers of long service times:** OLS of log planned service seconds per stop on log packages, log volume and a time-window flag, with station fixed effects and robust errors. In Power BI, key influencers runs on the same stop data.

## Findings

- **A median route has 151 stops and 241 packages.** At an estimated **2.8 minutes per stop**, about **64% of route time is spent at the door**, not driving. Stations range from 2.4 minutes per stop (DCH3, Chicago) to 4.3 (DSE2, Seattle), where routes are shorter (103 stops) and stops are slower.
- **Drivers' sequences run a median 9.6% more distance than a greedy compact tour**, and only 4.6% of routes beat it. Routes Amazon rated **High** deviate less (+7.8% vs +11.5% for Medium) and re-enter zones less (0.69 vs 0.89 times per route). Their distance per stop is also lower (0.155 vs 0.188 km).
- **0.84% of packages fail** (attempted or rejected). By station the range is 0.08% (DCH3) to 2.0% (DLA3). By zone prefix, **G-24 at DLA7 fails 5.1% of packages (19 of 375), six times the average**, followed by A-22 at DLA8 (2.8%).
- **Time windows:** 7.9% of packages carry one. By the estimate, about 1.2% of windowed packages are late, and the median lateness is 17 minutes when late. DCH4 is worst at about 5%.
- **What drives service time:** the number of packages at a stop, by far. Doubling packages multiplies planned service time by **1.52**, a time-window package by **1.37**, and parcel volume matters much less (elasticity 0.10). R² is 0.34. Median service seconds rise from 58 (1 package, no window) to 433 (5+ packages, with a window). Key influencers in Power BI agrees: stops with 5+ packages add about 241 seconds on average.

## Recommendation

1. **Plan stop time from package count and time windows, not only from distance.** The door, not the road, is two thirds of the route.
2. **Investigate zone prefix G-24 (DLA7) and A-22 (DLA8):** access, address quality or customer availability, since their failure rates are 3–6× normal.
3. **Use zone-contiguity as a sequencing rule** (finish a zone before leaving it). High-quality routes already behave this way, with fewer re-entries and less extra distance.
4. **Give multi-package stops (5+) their own service-time standard.** They take 5–7 minutes, which a flat per-stop allowance hides.

## Dashboard (Power BI, `powerbi/Last Mile Delivery Ops.pbix`)

**Built for:** delivery operations. The main operational view on the left, KPIs and filters in a right column. Every page has the same header: report name, buttons to move between pages, and the date the data runs to.

The model reads the Parquet marts through the `DataFolder` parameter.

| Page | Shows |
|---|---|
| Overview | KPIs, minutes per stop and failed rate by station, efficiency by route score |
| Zones | **Zone map** (zone centroids by longitude and latitude, sized by packages, filtered by a station slicer), **drill-down** column chart of failed rate (station → zone prefix → zone), worst zone prefixes (at least 300 packages) |
| Service time drivers | **Key influencers** on average service seconds (packages band, time window, volume band, station), median service time by packages and window, regression coefficients |
| Route efficiency | Each route's distance per stop vs sequence deviation, coloured by route score; deviation and zone re-entries by score |

Model features specific to this project:
- star schema (Stops → Routes → Station; Zones → Station);
- measures in display folders (Volume, Time, Quality, Zones, Route efficiency, Drivers), each with a format string and a description;
- coordinate measures carry the Latitude/Longitude data categories;
- the accent colour is sky blue (#0288D1).

**About the map.** The Bing map visual geocoded the zone codes to places in Europe and Asia, and the Azure Maps visual did not render in this Desktop build. The zone map is therefore a longitude × latitude scatter of zone centroids. It is exact, but has no basemap.

Validation (DAX against the notebooks / marts; all match):

| Check | Notebook | Power BI |
|---|---|---|
| Routes / stops / packages | 389 / 56,751 / 93,386 | 389 / 56,751 / 93,386 |
| Median stops per route / minutes per stop | 151 / 2.84 | 151 / 2.84 |
| Service share of route time | 64.2% | 64.2% |
| Failed rate overall / DLA3 / G-24 at DLA7 | 0.84% / 1.96% / 5.07% | 0.84% / 1.96% / 5.07% |
| Estimated late rate | 1.17% | 1.17% |
| Median sequence deviation, all / High | 9.57% / 7.82% | 9.57% / 7.82% |

Screenshots (exported from Power BI Desktop):

**Zones**

![Zones](docs/images/zones.png)

**Service time drivers**

![Service time drivers](docs/images/service_time_drivers.png)

**Route efficiency**

![Route efficiency](docs/images/route_efficiency.png)

## Limitations and next steps

- 389 of the routes, because of download speed (see Data). The subset is unbiased by station and date, but small
  per zone.
- Travel times and lateness are estimated, not measured.
- The greedy tour is a yardstick, not an optimal route.
- The data is CC BY-NC, so this analysis is non-commercial.

Next steps:

- Download the travel-time matrices for one station and replace the estimate.
- Compare driven sequences with a real solver (OR-Tools with time windows) instead of the greedy tour.
- Predict failed deliveries per stop from the zone, the package count and the time window.

## Reproduce

```bash
make all       # subset download (skipped if present) -> marts -> tests -> executed notebooks
```

## Layout

```
src/lastmile/   data.py (documented S3 subset), metrics.py (haversine, tours, zone switches, travel estimate), marts.py, query.py
sql/            route efficiency, failures by zone prefix, service time by package count (CTE-based, DuckDB)
notebooks/      01 routes and stops, 02 failures, lateness and drivers (executed)
tests/          distance and tour metrics, zone switches, reconciliation of stops / packages / routes
powerbi/        Power BI report (.pbix)
```
