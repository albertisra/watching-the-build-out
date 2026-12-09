# Open DOP source gaps: recheck against the state geodata portals

Status: final   Date: 2026-12-09   Author: literature-scout

Baseline: `docs/research/dop_sources.md` (retrieved 2026-11-18) is authoritative for the original
findings. This note rechecks the gaps that file leaves open: Saarland openness, the Hamburg aerial
versus satellite split, the Hessen endpoint and flight day, and flight-date availability in
Baden-Württemberg, Brandenburg, Rheinland-Pfalz and Schleswig-Holstein. Nothing in
`dop_sources.md` was modified; merging is up to the owner of that file.

Method. Read-only web research on 2026-12-09. I fetched the offices' own portal, product and terms
pages and, where a gap depended on a service, the service's GetCapabilities document plus one
GetFeatureInfo metadata query. No GetMap request was made, no imagery and no data file was
downloaded. Only services built for programmatic access (OGC WMS) were queried, and only their
metadata endpoints. Tags as in `dop_sources.md`: VERIFIED means seen on the office's own page or
service today; SECONDARY means a credible secondary source, usually an official metadata
catalogue; UNVERIFIED means not confirmed, with the blocker named. All URLs were accessed on
2026-12-09.

## Saarland (SL)

Where the baseline stands: not usable. LVGL pages returned HTTP 403 to the project client and the
only LVGL WMS terms read then charged for any use beyond viewing.

What changed:

- The LVGL pages load today; no 403 from this client. The OpenData page of the LVGL (standard
  article dated 28.05.2025) states: "Das Landesamt für Vermessung, Geoinformation und
  Landentwicklung (LVGL) stellt einen Großteil seiner Geobasisdaten der Allgemeinheit offen zur
  Verfügung." Source: https://www.saarland.de/lvgl/DE/themen-aufgaben/themen/opendata VERIFIED.
- The shop Open Data page states the terms: open geobasisdata "ohne Einschränkung zur freien
  Nutzung, zur Weiterverbreitung und zur freien Weiterverwendung", a map-supported download
  portal in which "Die ausgewählten Daten sind anschließend kostenfrei downloadbar", licence
  dl-de/by-2.0, required credit "© GeoBasis DE/LVGL-SL (Jahr der Bereitstellung)". The dataset
  category "Digitale Orthophotos" is listed with "offene Bereitstellung".
  Source: https://www.shop.lvgl.saarland.de/index.php?option=com_content&view=article&id=18&metaauthor=odata
  VERIFIED.
- The DOP product page in the shop ("Kategorieseite True Orthophotos") names the product and its
  currency: flight year 2026, "Befliegungszeitraum 06. bis 27. April 2026 und 24./25. Mai 2026
  sowie 19. Juni 2026", entzerrt über ein bildbasiertes Oberflächenmodell (bDOM), RGB with an
  optional fourth near-infrared channel or CIR, "Die Standardauflösung der Bilder ist 20cm",
  "Die Standardabgabe erfolgt im Format TIFF", free test data available.
  Source: https://www.shop.lvgl.saarland.de/index.php?option=com_virtuemart&view=category&virtuemart_category_id=1070&Itemid=475
  VERIFIED.
- Earlier flights are open too: a MetaVer record describes an INSPIRE download service (ATOM) for
  ATKIS DOP20 of the 2023 flight, licence dl-de/by-2.0, credit "© GeoBasis DE/LVGL-SL (Jahr)",
  keywords opendata and DOP2023, metadata changed 12.05.2026.
  Source: https://www.metaver.de/trefferanzeige?docuuid=2db386e5-9043-0002-a536-041e3cc8b24a
  SECONDARY.
- Services: the LVGL page "Verfügbare Geodatendienste" links to the Geoportal Saarland lists of
  INSPIRE services (https://geoportal.saarland.de/article/INSPIRE_Dienste/) and OpenData services
  (https://geoportal.saarland.de/app-article/geobasisdatenuebersicht/). Whether a DOP WMS is among
  them was not checked in this pass. Page VERIFIED
  (https://www.saarland.de/lvgl/DE/themen-aufgaben/themen/verfuegbareGeodatendienste), list content
  UNVERIFIED (not read).

Still unknown: no DOP WMS endpoint identified, so chip extraction would go through the shop's
map-based download flow; whether that flow needs an account is not stated on the pages read; which
flight years besides 2026 the shop offers was not checked. The 403 of 2026-11-18 may have been
client-specific, since the same pages load today from a plain fetch client.

## Hamburg (HH)

Where the baseline stands: not coded. The WMS mixes licence-clean aerial years with closed
satellite years (Maxar named in the service metadata) and exposed no way to tell them apart.

What changed:

- The Transparenzportal dataset "Luftbilder Hamburg - DOP Zeitreihe belaubt" (publisher LGV,
  licence dl-de/by-2.0, credit "Freie und Hansestadt Hamburg, Landesbetrieb Geoinformation und
  Vermessung (LGV)") now carries a per-year table for 2011 to 2024 covering both the belaubt and
  unbelaubt series, with type (∠ classic DOP, ∟ True-DOP), resolution, and a star meaning
  "Kein Download möglich (Lizenzbedingungen)". Restricted years per that table: unbelaubt 2022
  (∟ 20 cm, star), unbelaubt 2023 (∠ 30 cm, star), belaubt 2022 (∠ 50 cm, star). Licence-clean
  years: unbelaubt 2012, 2013, 2014, 2016, 2017, 2018, 2020, 2021 (each ∠ 20 cm); belaubt 2011,
  2013, 2015, 2016, 2019 (each ∠ 20 cm) and belaubt 2024 (∟ 20 cm).
  Source: https://suche.transparenz.hamburg.de/dataset/luftbilder-hamburg-dop-zeitreihe-belaubt
  VERIFIED.
- The dataset FAQ names the sensor behind one restriction: "Aufgrund von Lizenzbedingungen steht
  der Jahrgang 2022 [Pléiades 1A/B © CNES (2022), Distribution Airbus DS] nicht zum Download
  bereit." Same page, VERIFIED. The WMS Fees field still names the other closed source, "Maxar
  Products. Dynamic Product © 2023 Maxar Technologies", which matches the restricted 2023 unbelaubt
  year (30 cm). Source: WMS GetCapabilities
  https://geodienste.hamburg.de/wms_dop_zeitreihe_unbelaubt?SERVICE=WMS&REQUEST=GetCapabilities
  VERIFIED.
- Flight day: the FAQ states "Weitere Metadaten, wie Aufnahmedatum oder Aufnahmesystem, sind für
  jeden Jahrgang nach AdV-Standard im Downloadbereich hinterlegt." The statement is VERIFIED (same
  page); the metadata files themselves were not downloaded, their content UNVERIFIED.
- The WMS itself is unchanged: one layer, time dimension 2001/2026/P1Y, default 2026, MaxWidth and
  MaxHeight 4096, mixed licence note in Fees. VERIFIED (capabilities above). The per-year table
  covers 2011 to 2024 only, so the provenance of the 2025 and 2026 time steps, including the 2026
  default, is undocumented on this page.

Verdict: the split is now documented per year on the office's own dataset page. Chips can be
restricted to the licence-clean years listed above; the years 2022 and 2023 must be skipped, and
the default year 2026 must not be used without clarification.

## Hessen (HE)

Where the baseline stands: endpoint VERIFIED, flight day readable, cycle NOT OBTAINABLE.

What changed:

- The endpoint still works and the terms are unchanged: "Der automatisierte Abruf und die Nutzung
  der Geobasisdaten und der zugehörigen Metadaten sind kostenfrei. (§ 24 HVGG)"; any use without
  restriction or condition (§ 18 HVGG). Layers include he_dop20_rgb, he_dop20_cir and the queryable
  he_dop_rgb_info; MaxWidth and MaxHeight 3000. Source: GetCapabilities
  https://www.gds-srv.hessen.de/cgi-bin/lika-services/ogc-free-images.ows?SERVICE=WMS&REQUEST=GetCapabilities
  VERIFIED.
- Flight day still readable: a GetFeatureInfo on he_dop_rgb_info today (text/plain, 101 m window at
  500000, 5560000, EPSG:25832) returned `name = 'dop_499500_5560000'`, `aufloesung = '20'`,
  `bezug = 'BDOM'`, `flugjahr = '2025'`, `bildflug = '19-08-2025'`, `aenderung = '12-10-2026'`.
  VERIFIED.
- The cycle is now stated on the product page: "Seit 2008 werden die Digitalen Orthophotos im
  2-Jahresturnus erneuert." The page also confirms DOP20 RGBI at 20 cm, the move to TrueDOP from
  2020, and the free routes (Downloadcenter RGB JPEG, Shop RGB TIFF, WMS RGB and CIR).
  Source: https://hvbg.hessen.de/landesvermessung/geotopographie/luftbilder/digitale-orthophotos-true-orthophoto
  VERIFIED.

Verdict: no open item remains for Hessen in the gaps table. Endpoint, flight day and cycle are all
verified.

## Baden-Württemberg (BW)

Where the baseline stands: flight date per location NOT OBTAINABLE; the WMS layers are not
queryable and the LGL page links only a viewer.

What is still true:

- The LGL DOP20 page is unchanged in substance: "DOP20 sind in der Regel Open Data", cycle
  "Ab 2021/2022 im 2-Jahres-Turnus", "Sommerbefliegung mit Belaubung bis 2025. Ab 2026 eine
  Befliegung für DOP20 und DOP10", TrueDOP since 2020, and the flight overviews still only as a
  Geoportal-BW viewer permalink (https://www.geoportal-bw.de/?permalinkId=52724deb-b567-42c8-a89a-982e5be0128b).
  Source: https://www.lgl-bw.de/Produkte/Luftbildprodukte/DOP20/index.html VERIFIED.
- No tile index or queryable service with flight dates was found on the pages read. The Open GeoData
  portal offers DOP20 RGB and RGBI downloads in 2 km x 2 km tiles ("Der Datensatz kann in
  Kacheleinheiten von 2 km x 2 km heruntergeladen werden", "das Landesamt ... lässt jährlich ca.
  die Hälfte der Landesfläche ... neu befliegen"), and an LGL article reports portal data updates
  including "DOP20RGB delta (Gesamte Befliegung von 2025)" and a new API. Sources:
  https://opengeodata.lgl-bw.de and
  http://www.lgl-bw.de/artikel-detailseite/Aktualisierung-der-Geodaten-im-Open-GeoData-Portal-und-erweiterte-Zugriffsmoeglichkeiten-via-API
  SECONDARY. The LGL metadata record for the WMS repeats "Jährliche Aktualisierung von ca. 50 %
  der Landesfläche": https://metadaten.geoportal-bw.de/geonetwork/srv/api/records/4927a198-e9ce-da9a-a5ef-c11f21ff173f
  SECONDARY.
- Whether the downloadable tile ZIPs carry a per-tile flight-date sidecar is not readable without
  downloading one tile. UNVERIFIED (a small download, not done in this read-only pass).

Verdict: the BW flight-date gap stays open. One concrete next step exists: download a single
2 km tile ZIP from the Open GeoData portal and check it for a metadata sidecar; that needs the
author's approval because it is a download.

## Brandenburg (BB)

Where the baseline stands: flight date NOT OBTAINABLE; GetFeatureInfo on bb_dop_info returned
HTTP 500 twice; the office pointed to its Aktualitätenviewer.

What changed:

- bb_dop_info still fails. My GetFeatureInfo today (text/plain, 101 m window at 455000, 5800000,
  EPSG:25832, on the layer bb_dop_info of https://isk.geobasis-bb.de/mapproxy/dop20c/service/wms)
  returned HTTP 500 again. VERIFIED (negative). The capabilities are unchanged: layers bebb_dop20c
  and bb_dop_info, dl-de/by-2.0, MaxWidth and MaxHeight 8000. VERIFIED.
- New service: "WMS BB Bildflugplanung" at https://isk.geobasis-bb.de/ows/bildflug_wms, licence
  dl-de/by-2.0, no access restrictions, queryable layers bfp_0 (Bildflugplanung DOP20 2026), bfp_1
  (planning 2027) and bf_stand (Bildflugstand aktuelles Jahr DOP20). VERIFIED (GetCapabilities,
  plus the service metadata page
  https://geoportal.brandenburg.de/detailansichtdienst/render?view=gdibb&url=https%3A%2F%2Fgeoportal.brandenburg.de%2Fgs-json%2Fxml%3Ffileid%3Db9bf61e5-e532-43b3-84e1-ee40e3c91435).
- Flight days are now machine-readable for the current flight year. My GetFeatureInfo on bf_stand
  today (text/plain, 101 m window at 400000, 5800000, EPSG:25833) returned `Losname =
  'Königs Wusterhausen'`, `Befliegungsjahr = '2026'`, `Losnummer = '18'`, `Losfläche = '1120'`,
  `Bildflug_durchgefuehrt = '27.Mai, 27.Juni'`, `Luftbild_verfuegbar = ''`. The date is per flight
  lot, not per pixel. VERIFIED.
- Limits: bf_stand covers the current flight year only. The flight days of the older blocks
  inside the current DOP service (mixed 2020 to 2025 stands) remain unreadable in services.
- Beyond the named gap: the historical DOP20 RGBI are now open as year-slice services too. LGB
  press release of 07.08.2026: the historical DOP20 (slices 2009 to 2012, 2013 to 2015, 2016 to
  2018, 2019 to 2021 with Berlin, 2022 to 2024 with Berlin) are now also served as WCS, free via
  GEOBROKER under the licence conditions. Source:
  https://geobasis-bb.de/lgb/de/presse/pressemitteilungen/~07-08-2026-technische-neuerung-historische-dop20-rgbi
  VERIFIED. This updates the baseline row "historical not open as stated".

Verdict: the BB flight-date gap is partially closable now. Current-year flight days per lot come
from bf_stand GetFeatureInfo; a small code addition covers it. Older years stay open (bb_dop_info
still HTTP 500), and the historical year-slice services give per-year, not per-day, timing.

## Rheinland-Pfalz (RP)

Where the baseline stands: flight day NOT OBTAINABLE; the info layer returns a production date
only.

What is still true:

- The current service is unchanged. GetCapabilities today shows layers rp_dop20 (not queryable)
  and rp_dop20_info (queryable), licence dl-de/by-2.0, MaxWidth and MaxHeight 10000.
  Source: https://geo4.service24.rlp.de/wms/rp_dop20.fcgi?SERVICE=WMS&REQUEST=GetCapabilities
  VERIFIED.
- The info layer still returns production data only. My GetFeatureInfo today (text/plain, 101 m
  window at 400000, 5550000, EPSG:25832) returned `gid = '3230'`,
  `publikation = '2024-12-16 08:17:04.108'`, `name = 'dop20rgbi_32400_5548'`,
  `erstellung = '06.08.2024'`, `aktualisierung = 'n/a'` and a CSW link. No flight day.
  VERIFIED (negative for the flight day).

What changed:

- A per-year historical service now exists and is open: "WMS RP HIST DOP20", served through
  https://www.geoportal.rlp.de/mapbender/php/wms.php?inspire=1&layer_id=74170&withChilds=1&REQUEST=GetCapabilities&SERVICE=WMS
  with GetMap and GetFeatureInfo at https://geo4.service24.rlp.de/wms/rp_hkdop20.fcgi, licence
  dl-de/by-2.0, title "Luftbild RP historisch (Layer pro Jahr)", keyword years 1994 to 2025, and
  at least one queryable per-year metadata layer (rp_dop20_info_2006, "Informationen zu den
  Digitalen Orthophotos Jahrgang 2006"). The full per-year layer list was not enumerated in this
  pass. VERIFIED.
- Whether the per-year metadata layers of the historical service carry the flight day was not
  tested. UNVERIFIED (one GetFeatureInfo per candidate layer, not done in this pass).

Verdict: the RP flight-day gap stays open for the current service. The historical route is now a
verified candidate: per-year layers back to 1994 under dl-de/by-2.0, whose info layers are worth
one test query each.

## Schleswig-Holstein (SH)

Where the baseline stands: flight date and cycle NOT OBTAINABLE; the LVermGeo SH site was
unreachable (connection refused) on 2026-11-18.

What changed:

- The LVermGeo SH pages load today. The product page states the cycle: "Das Landesamt lässt
  jährlich etwa 50 Prozent der Landesfläche Schleswig-Holsteins neu befliegen. Seit dem Jahr 2019
  werden ausschließlich 4-kanalige TrueDOPs mit einer Bodenauflösung von 20 cm hergestellt."
  Source: https://www.schleswig-holstein.de/DE/landesregierung/ministerien-behoerden/LVERMGEOSH/Service/serviceGeobasisdaten/geodatenService_Geobasisdaten_DOP_analog
  VERIFIED. The cycle gap (50 percent per year, so full coverage every two years) is closed.
- The current open WMS is unchanged: one layer sh_dop20_rgb, no info layer, no time dimension,
  CC BY 4.0 with the credit "© GeoBasis-DE/LVermGeo SH/CC BY 4.0". Source: GetCapabilities
  https://dienste.gdi-sh.de/WMS_SH_DOP20col_OpenGBD?SERVICE=WMS&REQUEST=GetCapabilities VERIFIED.
  The service page (last update 10.10.2023) says the free service contains "4 Layer mit der
  jeweiligen Aktualität", which does not match the one image layer in the capabilities; the page
  probably counts across services. Source:
  https://www.schleswig-holstein.de/DE/landesregierung/ministerien-behoerden/LVERMGEOSH/Service/serviceGeobasisdaten/serviceWms/serviceGeobasisdatenWmsDop20
  VERIFIED (statement), the mismatch noted as observed.
- Historical layers exist as a service: WMS_SH_DOP20col_hist_OpenGBD with three layers,
  SH_DOP20_2021, SH_DOP20_2022 and SH_DOP20_2023 ("Der Dienst beinhaltet 3 Layer mit der nahen
  Historie des jeweiligen aktuellen Bildflugs"). Source: GetCapabilities
  https://dienste.gdi-sh.de/WMS_SH_DOP20col_hist_OpenGBD?service=wms&version=1.3.0&request=getCapabilities
  VERIFIED. Contradiction in that document: the abstract still calls the service "einen
  kostenpflichtigen Web Map Service", while the Fees field requires CC BY 4.0, AccessConstraints
  is NONE and the keyword list contains opendata. The licence field governs, but the abstract
  should be treated as stale until the office confirms; flagged here rather than smoothed over.
- Per-tile flight dates exist as metadata records. Two tile records of LVermGeo SH visible in the
  GDI-DE catalogue today: "Das digitale Orthophoto 32493-5981 wurde am 2024-09-18 aufgenommen ...
  Die voraussichtlich nächste Befliegung für diese Kachel ist im Jahr 2026 geplant" and tile
  32526-6004 "wurde am 2024-07-26 aufgenommen". Both name LVermGeo SH Vertrieb Geobasisdaten as
  the point of contact and the parent dataset "Digitale Orthophotos (DOP20)". My direct fetches of
  the record pages failed (transport error, twice), so the content is cited from the catalogue's
  search results. Sources:
  https://gdk.gdi-de.org/geonetwork/srv/api/records/29de5b87-20a5-4f75-bd8c-3740695ce0a4 and
  https://gdk.gdi-de.org/geonetwork/srv/api/records/0891faca-f817-4ec6-a098-49385a0fd6f3 SECONDARY.
- A WCS for the SH DOP20 also exists in the same catalogue ("Digitale Orthophotos (DOP20, WCS,
  Schleswig-Holstein, farbig)", metadata date stamp 2026-09-01):
  https://gdk.gdi-de.org/geonetwork/srv/api/records/7867d7f1-083f-4d21-8cc3-a49db98b2cbb SECONDARY.
  The SH open-data catalogue lists the dataset "Digitale Orthophotos (DOP20)" with WMS, WMTS and
  ATOM resources, published 13.12.2024:
  https://opendataportal.lsh.uni-kiel.de/dataset?organization=lvermgeo SECONDARY.
- Still missing: a bulk, machine-readable tile index that joins tile id to flight date. The
  per-tile records are individually queryable in catalogues, but no index file or service
  exposing them in one request was found in this pass. UNVERIFIED whether one exists; the SH
  metadata catalogue (sh-mis.gdi-sh.de, linked from the service page) is the place to ask next.

Verdict: the SH cycle gap is closed and the site is reachable. The flight-date gap is partly
closable: the flight date of any tile exists as a metadata record, and a chip could be dated by
joining its tile id against those records, but that join needs either a bulk index (not found) or
per-tile catalogue queries (engineering plus load questions for the author).

## Closing table

| State | Gap in dop_sources.md (2026-11-18) | Recheck result (2026-12-09) | Verdict |
|---|---|---|---|
| Saarland | openness NOT OBTAINABLE (403, default charges) | open data confirmed: dl-de/by-2.0, 20 cm True Orthophotos, free download, flight periods of the 2026 flight printed on the product page | closable now; author decides whether to add SL; DOP WMS still to be looked up in the Geoportal OpenData list |
| Hamburg | aerial vs satellite split NOT OBTAINABLE | official per-year table marks the closed years (unbelaubt 2022 and 2023, belaubt 2022, named Pléiades and Maxar) and lists the clean aerial years | closable now with a year whitelist; author picks the years; 2025 and 2026 time steps remain undocumented |
| Hessen | endpoint and flight day to recheck; cycle not stated | endpoint and flight day re-verified live; cycle now stated (2 years since 2008) | closed, no action |
| Baden-Württemberg | flight date per location not obtainable | unchanged: viewer only; Open GeoData tiles and API exist, no flight-date index found | stays open; optional single-tile download to check for a metadata sidecar, needs the author |
| Brandenburg | flight date not obtainable (info layer HTTP 500) | info layer still HTTP 500; new Bildflugplanung WMS returns flight days per lot for the current year; historical DOP now open as WCS year slices | partially closable now (current year via bf_stand); older years stay open |
| Rheinland-Pfalz | flight day not obtainable (production date only) | current info layer unchanged; per-year historical service (1994 to 2025) now verified as open | flight day stays open for current flights; historical info layers worth one test query each |
| Schleswig-Holstein | flight date and cycle not obtainable; site unreachable | site reachable; cycle stated (50 percent per year); current WMS unchanged; per-tile flight dates exist as metadata records; hist layers 2021 to 2023 exist, licence field open, abstract contradictory | partly closable via the tile-metadata route (engineering); no permission request needed for the open parts |

No permission request is newly required for these seven states; everything verified above is open
data under dl-de/by-2.0, CC BY 4.0 or statutory open terms. The open Mecklenburg-Vorpommern
question (permission for external use) is out of scope here and unchanged.

## Suggested next steps, in order of value for the pipeline

1. Brandenburg: code a GetFeatureInfo lookup on bf_stand (current-year flight days per lot) and
   retest bb_dop_info once per quarter.
2. Hamburg: fix the year whitelist from the dataset table, request only the clean aerial years
   through the time parameter, and read the per-year AdV metadata from the download area for the
   flight day.
3. Saarland: look up a DOP WMS in the Geoportal OpenData service list; if none exists, the author
   decides whether the shop download flow is worth coding for four potential negatives.
4. Schleswig-Holstein: ask the SH metadata catalogue for a bulk tile index with the recording
   date; if absent, a CSW harvest of the tile records is the fallback.
5. Baden-Württemberg and Rheinland-Pfalz: one test download (BW) and one test query per historical
   info layer (RP), both small, both needing a go from the author.
