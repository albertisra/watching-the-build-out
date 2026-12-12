# PV track labels (task PV1)

Quantity type: observed (OSM mapping and registry), no detected or modelled values. Code `src/bo/data/pv_labels.py`,
tests `tests/test_pv_labels.py`, counts `results/dl/pv1_label_summary.csv`.

## Method
1. OSM solar polygons from the local Geofabrik extract (18 Nov 2026): closed ways with power=plant and plant:source=solar,
   or power=generator, generator:source=solar and generator:method=photovoltaic. Ways with a roof location or any building
   tag are dropped. Area computed in EPSG:3035, at least 1 ha kept. Result 7,350 polygons (3,845 plant, 3,505 generator),
   median 3.2 ha, quartiles 1.9 and 5.8 ha, maximum 241 ha (`data/processed/registry/osm/osm_solar_farms.parquet`).
2. Registry ground_pv sites with status "In Betrieb" and coord_unc_m <= 50 m are matched to the nearest polygon when the
   point lies inside or within 200 m. Only position, uncertainty, status, net power, federal state are read; no registry
   date column is loaded (`assert_no_registry_dates`). Status and capacity serve stratification only.
3. Classes: A = OSM polygon plus operational registry match (3,186), B = OSM only (4,164), C = registry only (1,679).
4. Negatives: look-alikes from `osm_hard_negative_candidates.parquet` and 4,000 random land points, each at least 1 km
   from any OSM solar polygon (centroid and every 5th vertex) and from any registry PV or battery site (all statuses).
5. Block and fold from the 50 km grid of `blocks_v1` (blocks without a queue site have no fold). Candidates with a chip
   footprint in a fold-0 block, within 2 km of a fold-0 site, or within 2 km of any queue site
   (`bo.dl.pool_ee.exclusion_reasons`) go to `data/processed/dl/pv_held_out_fold0_candidates.parquet` (5,822 rows, never
   fetched). Candidates within 1 km of a current pool site are also skipped.
6. Fetch list `data/processed/dl/pv_fetch_list.parquet`: 400 class A (capacity class 1-5 MW 151, 5-20 MW 151, 20-100 MW 97,
   >=100 MW 1, round-robin over states, seed `bo.paths.SEED`) plus 100 look-alike and 100 random negatives.

## Limitations
* OSM completeness is unknown; class B and the negatives can contain unmapped parks. Negatives are screened against OSM
  and the registry only.
* Mapping date is unknown: "built" means built by the extract date, not at any imagery date. Class A says nothing about
  when construction happened and must not be used for timing.
* Only closed ways are read; parks mapped as multipolygon relations are missing, which biases against the largest parks.
* Few registry matches exist at 100 MW and above (one in the fetch list), so that class cannot be balanced.
* A fold of a candidate is the fold of its 50 km block; 79 fetch-list entries lie in blocks with no queue site (no fold).
* A fetch-list entry could still mix with development folds by block; split by `block_id` downstream.

Licence: contains information from OpenStreetMap, (c) OpenStreetMap contributors, ODbL 1.0. These files are derived
databases and must stay under ODbL.

## v2 relations (task PV1b)
Code: `bo.data.pv_labels.extract_osm_solar_v2` (`uv run python -m bo.data.pv_labels --v2 --extract`). Three streaming passes
over `germany-latest.osm.pbf` (extract date 2026-11-18): relations tagged with the same rules (`is_ground_solar`), their
member ways, the needed nodes. Outer member ways are merged and polygonized, inner rings subtracted, area in EPSG:3035,
minimum 1 ha. Untagged relations whose outer way carries the tags are not read as relations (the closed way is already in v1).

Counts (log of the run; observed, OSM):
* 521 tagged multipolygon relations read; 2 incomplete (members missing); 353 reach 1 ha.
* Deduplication: a way that is a member of a kept relation is dropped (32), then any polygon more than 80 % covered by
  larger kept polygons is dropped (relation wins ties). In total 407 of the 7,350 v1 ways are absent from v2 (32 members,
  375 covered by a relation or a larger way). The v2 table has 7,254 polygons, 311 of them relations.
* Relations kept after dedup, by area (polygons / total ha): 1-5 ha 81 / 247; 5-20 ha 161 / 1,786; 20-100 ha 56 / 2,375;
  >=100 ha 13 / 2,494. Ways in v2: 4,773 / 1,979 / 182 / 9 polygons in the same classes (11,994 / 17,509 / 6,743 /
  1,271 ha). Relations therefore add 4 times the >=100 ha polygons of ways and about 36 % of the area above 20 ha.
* Files: `data/processed/registry/osm/osm_solar_farms_v2.parquet`, `data/processed/dl/pv_label_candidates_v2.parquet`,
  `pv_held_out_fold0_candidates_v2.parquet` (5,730 rows), summary `results/dl/pv1b_label_summary.csv`.
  Class A with capacity class in v2: 1-5 MW 2,062; 5-20 MW 1,113; 20-100 MW 181; >=100 MW 13.

Supplement list `data/processed/dl/pv_fetch_list_large.parquet` (74 rows, ODbL derived): class A >=100 MW 1, class A
20-100 MW 23, 50 large look-alikes (>= 10 ha, 4 to 13 per category: car park, greenhouse, industrial yard, quarry,
warehouse roof). The target of 150 at 20-100 MW is not reachable: of the 13 class A parks >= 100 MW, 11 are held out
(fold-0 block, 2 km fold-0 or queue rule); of the 181 at 20-100 MW, 60 are held out, 4 are near a pool site and the
rest are mostly in the v1 fetch list (97). Candidates within 500 m of a v1 fetch-list point are skipped, because a
relation can replace a v1 way at the same park. Columns `extent_max_m` (longest side of the minimum rotated rectangle) and
`extent_eq_m` (square-equivalent side) let the model step choose a crop; look-alikes have only `extent_eq_m` (the source
table has no geometry). The chip centre is the polygon centroid. Class B large parks (OSM only, >= 50 ha, available):
9, not in the list. Fold of the supplement: A folds 1/2/3/4 = 1/7/7/9; look-alikes 1/2/3/4/none = 7/15/10/10/8.
The 1,000 m look-alike screen against OSM now uses v2 polygons. Class sizes differ slightly from v1 because of dedup.
