# Historic MaStR snapshots: availability (task D2, 2026-12-10)

Researched by web fetch on 2026-12-10. Nothing was downloaded. Sizes are as listed on the page (KB as printed, so GB are decimal approximations computed from them).

## Verdict

Yes. The Bundesnetzagentur itself publishes quarterly "Stichtag" full exports, 16 files from 2023-04-01 to 2026-10-01, under the same licence as the daily export (Datenlizenz Deutschland Namensnennung 2.0). They are the only openly available snapshots found that are complete and official. They give registry status as it was on each quarter start, which removes the main weakness of the back-test (status and planned dates are overwritten in the current export; see `docs/data_card_registry.md`, comparison section, which already names the 2025-10-01 snapshot).

## Sources

1. Official download page: https://www.marktstammdatenregister.de/MaStR/Datendownload
   * Daily export "Gesamtdatenauszug vom Vortag" (file of 2026-12-10, about 3.26 GB) and the 16 Stichtag exports below.
   * Format XML in zip, plus a documentation zip per date (about 1.4 MB).
   * Licence: Datenlizenz Deutschland Namensnennung Version 2.0 (as stated on the page; terms of use via the Impressum link).
   * Link pattern: `https://download.marktstammdatenregister.de/Stichtag/<file name>`. 2024 to 2026 files are `Gesamtdatenexport_YYYYMMDD_<version>.zip`; 2023 files carry an additional 32 character hash.
   * Retention policy is not stated on the page; older Stichtage than 2023-04-01 are not listed, so none should be assumed.
2. open-MaStR (OpenEnergyPlatform): https://github.com/OpenEnergyPlatform/open-MaStR. Software AGPL-3.0-or-later, data under DL-DE-BY-2.0 with attribution to the Bundesnetzagentur. It downloads the current daily dump; the page does not mention archived snapshots. The maintainers publish a cleansed CSV dataset on Zenodo, DOI 10.5281/zenodo.6807425. The versions of that record could not be listed (the API call returned 404), so dates covered and size are unverified. Treat as unconfirmed.
3. Zenodo search and OEP (Open Energy Platform): a Zenodo search page returned no usable records through the fetch tool; OEP was not checked. Both remain open, low priority because source 1 is complete.

## Stichtag exports (from source 1)

| Stichtag | Version | Size (KB) | Approx GB |
|---|---|---|---|
| 2023-04-01 | 22.2 | 1,267,530 | 1.27 |
| 2023-07-01 | 23.1 | 1,377,728 | 1.38 |
| 2023-10-01 | 23.1 | 1,525,114 | 1.53 |
| 2024-01-01 | 23.1 | 1,651,644 | 1.65 |
| 2024-04-01 | 23.2 | 1,776,865 | 1.78 |
| 2024-07-01 | 24.1 | 1,958,858 | 1.96 |
| 2024-10-01 | 24.1 | 2,105,751 | 2.11 |
| 2025-01-01 | 24.2 | 2,232,590 | 2.23 |
| 2025-04-01 | 24.2 | 2,333,570 | 2.33 |
| 2025-07-01 | 25.1 | 2,481,702 | 2.48 |
| 2025-10-01 | 25.1 | 2,619,604 | 2.62 |
| 2025-10-01 | 25.2 | 2,641,454 | 2.64 |
| 2026-01-01 | 25.2 | 2,754,347 | 2.75 |
| 2026-04-01 | 25.2 | 2,830,034 | 2.83 |
| 2026-07-01 | 26.1 | 2,987,827 | 2.99 |
| 2026-10-01 | 26.1 | 3,142,869 | 3.14 |

Total of the 16 files: about 37 GB.

## Constraints for use

* Every file is above the 200 MB limit of this task and above the free disk (about 6 GB); each needs a download of 1.3 to 3.1 GB. The total is below the 50 GB rule, but a download needs the author's go-ahead and disk space (external disk, or stream and reduce each file to the in-scope battery and ground PV units immediately, keeping only a small parquet per snapshot).
* The same pipeline (`src/bo/data/registry.py`) should parse them; schema changes between versions 22.2 and 26.1 need a check.
* What a time series of snapshots would give: planned units and their planned dates as they stood at each quarter (planned to operating transitions, slippage of planned dates, units that disappear), a real out-of-sample back-test base for the pipeline, and a test of the reconstructed 2025-10-15 planned class.
* Circularity guard: snapshot dates are registry dates and stay in `reg_` columns, excluded from detector inputs.

## Proposed new source (not yet in `docs/data_sources.md`)

"MaStR Stichtag exports 2023-04-01 to 2026-10-01", same licence and attribution as the existing MaStR row. To be added when the author approves the download.
