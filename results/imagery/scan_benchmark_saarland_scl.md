# National scan benchmark: Saarland (SCL-only), 2024-01-01 to 2024-12-31

Written by `src/bo/imagery/scan_cli.py`. Quantities labelled **measured** come from this run
(counters in `results/imagery/quota_log.csv`, stage `scan_benchmark_scl`); **modelled** quantities are
plain area scaling of the measured ones and carry no uncertainty estimate.

## Setup (measured)

- State outline: Natural Earth admin-1, area 2,654 km2 (low accuracy, benchmark only).
- Platform: Planetary Computer `sentinel-2-l2a`, anonymous, COG windowed reads, 8 reader threads per
  month and strip. Nothing is stored: the SCL-only variant writes no candidate polygon.
- Band set: SCL only at 20 m through the COG overviews (`--bands scl`, `ScanConfig.bands = ()`,
  `ScanConfig.scale = 2`): the same STAC search, scene cloud filter, tile grid, strip reading and
  per-item handling as the four-band run, with the three reflectance bands dropped. Scene cloud cover
  below 60 percent from STAC metadata. The tile geometry comes from one B04 COG header open per
  tile-part, as in the four-band run; those header bytes are inside the measured total below and the
  counting proxy cannot separate them.
- Months: 12. Tiles processed: 4 (tile-part pairs). Items read: 154.

## Cost (measured)

| Quantity | Value |
|---|---|
| Wall-clock time | 1.1 min |
| Bytes received by GDAL (counting proxy, TLS included) | 0.14 GB |
| TLS tunnels opened | 849 |
| COG opens / window reads | 575 / 575 |
| STAC searches | 1 |
| Decoded bytes returned to Python | 0.94 GB |
| Candidate polygons kept | 0 (by construction; the candidate rule was not run) |

HTTP requests inside GDAL are not visible to Python; the tunnel count is a lower bound because curl
reuses connections. No Sentinel Hub or openEO quota was used by the scan.

## Scaling to Germany (modelled, area factor 135)

Linear scaling of the measured cost by area and then by months to a 12-month window (12
months were run), same band set (SCL only): about 18.6 GB read and about
2 hours of wall-clock time on this machine and
connection, one year of Germany. Real figures will differ: the state outline excludes tile
margins that a national run shares, the cloud filter and overlap vary by region, and the
benchmark state is one small region with its own land cover and cloud regime. The access note's
range for all bands at 10 m is
7 to 34 TB per year (`docs/research/access_platforms.md`, derived); the SCL-only band set and 20 m
overview read are what bring the figure down.

## Limits

- This is an I/O cost benchmark of the SCL-only read, stage 1 of a possible two-stage design
  (option D in `docs/research/scan_design_options.md`). The candidate rule (A35) was not run because it
  needs reflectance bands: NDVI from B04 and B08 and the B11 no-fall term. Candidates are 0 by
  construction, not a measured 0, and no candidate polygon is written.
- An SCL-based screen rule does not exist yet, so this file says nothing about which cells a screen
  would flag. The flagged fraction of cells stays a planning variable, not a measurement.
- 20 m pixels (400 m2) cannot resolve a 1 MW battery site (R2); a screen built on this layer inherits
  that limit.
- Contains modified Copernicus Sentinel data 2024.

```json
{"tiles": 4, "items_read": 154, "elapsed_s": 65.846, "net_bytes": 137951377, "n_candidates": 0, "months": 12, "scale": 2, "bands": 1}
```
