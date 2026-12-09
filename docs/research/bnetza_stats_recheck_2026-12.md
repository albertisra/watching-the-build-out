# Recheck of the official BNetzA and SMARD battery storage statistics
Status: complete   Retrieved: 2026-12-09   Author: literature-scout

Purpose: Phase 5 divides the image derived construction stock by the BNetzA connection commitments
registered in `results/registry/bnetza_commitments.csv`. This note rechecks whether an official release
newer than the registered ones exists. Research only; no number in `results/` changes through this note.
Scope: battery storage statistics. The monthly PV Zubau tables (facts 13 and 14 of the registered note)
were not rechecked.

## What the repo registers today
- `docs/research/bnetza_storage_stats.md` (retrieved 2026-11-12), key facts 1 to 17: 2025 requests 18,158
  with about 573.5 GW and about 1,583 GWh; 2025 commitments 1,937 with 54.2 GW and 142.4 GWh including
  older requests, and 1,468 with 33.9 GW and 98.8 GWh for 2025 requests only; ÜNB figures to Stichtag
  01.04.2026 (23 requests, 64 commitments, about 24.7 GW, 55.4 GWh); 2024 first release about 3,800
  commitments with about 25 GW and 46 GWh, later revised; installed large batteries about 2.4 GW gross and
  3.2 GWh usable at MaStR Stichtag 15.10.2025 with about 5.0 GW and 10.4 GWh planned; SMARD installed
  medium voltage and above 1,292 units with about 3.6 GW and about 6 GWh.
- `results/registry/bnetza_commitments.csv`: four rows, all `quantity_type` observed, source
  `docs/research/bnetza_storage_stats.md`: `2025_including_older_requests` 54200.0 MW / 142400.0 MWh,
  `2025_requests_only` 33900.0 / 98800.0, `2024_implied_revision` 24748.858447488587 / 46384.36482084691
  (derived), `2024_first_release` 25000.0 / 46000.0.
- `docs/data_sources.md`: the BNetzA / SMARD row (CC BY 4.0, VERIFIED for SMARD) and the SMARD market row
  with the instruction to recheck the HEDWIG status before publication.
- Consumer: `src/bo/scenarios/uncertainty.py` reads the CSV with schema checks and uses the named sets of
  plan 7.5 (SC8, SC12).

## What is published today, accessed 2026-12-09

| # | Fact | Tag | Source |
|---|------|-----|--------|
| 1 | The SMARD survey article is unchanged and remains the newest commitments release. Title "Stand der Batteriespeicheranfragen 2025/2026", dated 20.08.2026; every figure matches the registered facts (18,158 / 573.5 GW / 1,583 GWh; 1,937 / 54.2 GW / 142.4 GWh; 1,468 / 33.9 GW / 98.8 GWh; ÜNB 2026 to Stichtag 01.04.2026 as registered; installed 1,292 / 3.6 GW / 6 GWh; "Die Angaben für 2024 wurden nachträglich aktualisiert"). No newer survey edition exists on any BNetzA or SMARD page opened today | VERIFIED | [1] |
| 2 | The BNetzA Stromspeicher page is unchanged: footer "Stand: 17.03.2026", MaStR figures still Stichtag 15.10.2025 (about 2.4 GW gross, 3.2 GWh usable in operation; about 5.0 GW, 10.4 GWh planned). This answers open question 7 of the registered note: the MiSpeL FAQ block states "(Stand der Veröffentlichung bzw. Aktualisierung der FAQ: 01.10.2026)" and describes the MiSpeL Festlegung of 01.10.2026, so the FAQ block was refreshed without the footer date being bumped; the installed figures were not refreshed | VERIFIED | [2] |
| 3 | Monitoringbericht 2026 (BNetzA and Bundeskartellamt), published 25.11.2026; it "analysiert die Daten des Jahres 2025 und berücksichtigt bereits relevante Entwicklungen aus dem Jahr 2026". It contains no commitments figures and no installed large battery GW or GWh stock figure (a text extraction of all 14064 lines of the PDF finds no "Netzanschlusszusagen", and Tabelle 7, capacity per state at MaStR Datenstand 05.11.2026, has no battery column). New battery relevant content: (a) steuerbare Erzeugungskapazitäten of about 66.7 GW at Stichtag 31.12.2025, up 1.1 GW on 2024, "Ursache hierfür war ein Kapazitätszuwachs bei großen Batteriespeichern", with the caveat that the ÜNB have drawn on MaStR for their annual report since 2025, so the value ranges may deviate (printed page 61); (b) expected additions to 2030 from plants in trial operation or construction, per § 35 EnWG notifications, net rated power of at least 10 MW per site: Batteriespeicher 702 MW (2026), 1,880 MW (2027), 515 MW (2028), total 3,097 MW, out of 5,347 MW for all carriers (methodology printed page 16, table printed page 71); (c) pumped and battery storage generated 10.8 TWh net (2024: 11.8) and drew 13.0 TWh. The report counts Batteriespeicher under "konventioneller Kraftwerksleistung"; its footnote explains that "steuerbar" now replaces "konventionell" because batteries have gained quantitative relevance. The PDF text carries no licence statement | VERIFIED | [3], [4] |
| 4 | IWR summary of the Monitoringbericht, 26.11.2026: same figures as the PDF on every value checked (3.1 GW batteries of 5.35 GW, "fast 58 Prozent"; 66.7 GW steuerbar). It also repeats the 2025 commitments figures (1,937 / 54.2 GW / 142.4 GWh) and the ÜNB 24.7 GW of 2026 to 01.04, citing the BNetzA release of August 2026; those figures are IWR context, not Monitoringbericht content | SECONDARY | [5] |
| 5 | First Reifegradverfahren cycle concluded, announced 01.12.2026 by TransnetBW for the four ÜNB (a TSO page, not BNetzA or SMARD): offers to 54 projects with about 23.4 GW, "überwiegend um Großbatteriespeicher (35 Angebote / 12,4 GW)"; before the procedure switch the ÜNB "hatten ... Netzanschlüsse vergeben mit Anschlussleistungen von rund 66,4 GW für Batteriespeicher (159 Projekte)"; 346 applications with 156 GW in the cycle. These are cycle offers under the new procedure, not survey Zusagen, so they are not comparable with the 2024 and 2025 series (consistent with fact 17 of the registered note) | VERIFIED (TSO source) | [6] |
| 6 | SMARD article "Entwicklung der Nettonennleistung": installed net rated power per carrier including Batteriespeicher; "Alle Werte sind vorläufig. Sie wurden zum Stichtag 26.06.2026 ausgewertet." The battery value sits in the chart data, which the page exports as CSV and XLS; it was not extracted in this pass, so the battery number itself is UNVERIFIED here. It would be a newer official installed capacity value if extracted | VERIFIED page, UNVERIFIED value | [7] |
| 7 | BNetzA Festlegung HEDWIG, press release of 27.11.2026: the Festlegung on the collection and publication of energy market data under § 111g EnWG has been issued, and selected data will be published on an overhauled SMARD platform. This is the status change that the SMARD row of `docs/data_sources.md` says to recheck before publication | VERIFIED | [8] |

## Recommendation for the author
1. No update decision is forced before the Phase 5 H4 analysis. No newer official commitments statistics
   exist; the SMARD article of 20.08.2026 is still the newest release and its figures are unchanged, so
   `results/registry/bnetza_commitments.csv` stands as registered and the plan 7.5 rho, flow and gap cells
   can proceed without change.
2. Optional, recommended: register the Monitoringbericht 2026 and its 3,097 MW battery figure for plants
   in construction or trial operation. It is a different quantity from commitments and measures the part of
   the pipeline closest to realisation, so it would strengthen the H4 narrative as a second observed
   anchor. The decision would involve a code path, not hand edited numbers: add the facts to
   `docs/research/bnetza_storage_stats.md`, add a `docs/data_sources.md` row (licence not stated in the
   PDF text, so confirm it first, rule 6), then extend the code that writes the commitments reference
   table or add a sibling table with the same `reference`, `source` and `quantity_type` columns; consuming
   it in `src/bo/scenarios/uncertainty.py` needs a new named set, because plan 7.5 fixes the current sets
   (SC8, SC12).
3. Before publication (Phase 7 or 8): rework the SMARD licence row of `docs/data_sources.md` per the
   HEDWIG Festlegung of 27.11.2026 and the announced overhauled platform, as the row already instructs.
4. Keep the Reifegradverfahren caveat: never add the ÜNB cycle offers or the 66.4 GW cumulative TSO figure
   to the 2024 and 2025 survey series. A 2026 ÜNB point beyond Stichtag 01.04.2026 would need its own
   registered source row and the procedure caveat, through the same code path.
5. Open items: the battery value of the SMARD Nettonennleistung chart (fact 6 above) can be pulled from the
   page's CSV export if a mid 2026 official installed capacity figure is wanted; the next survey edition
   (data year 2026) was not announced on any page opened today, so recheck once more before the paper is
   finalised; the Monitoringbericht licence is still to confirm.

## Sources
1. SMARD, "Stand der Batteriespeicheranfragen 2025/2026" ("Entwicklung bei ÜNB und VNB"), 20.08.2026.
   https://www.smard.de/page/home/topic-article/444/221208/entwicklung-bei-uenb-und-vnb . Accessed 2026-12-09.
2. Bundesnetzagentur, "Stromspeicher" topic page (footer Stand 17.03.2026; FAQ block updated 01.10.2026).
   https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/Speicher/start.html . Accessed 2026-12-09.
3. Bundesnetzagentur press release, "Monitoringbericht 2026: Wettbewerbliche und regulatorische
   Herausforderungen auf den Energiemärkten in Zeiten des Wandels", 25.11.2026.
   https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20261125_Monitoringbericht.html .
   Accessed 2026-12-09.
4. Bundesnetzagentur and Bundeskartellamt, Monitoringbericht 2026 (PDF, 14.8 MB).
   https://data.bundesnetzagentur.de/Bundesnetzagentur/SharedDocs/Mediathek/Monitoringberichte/MonitoringberichtEnergie2026.pdf .
   Downloaded and text extracted 2026-12-09.
5. IWR, "Monitoringbericht 2026: Batteriespeicher dominieren Zubau steuerbarer Leistung", 26.11.2026.
   https://iwr.de/news/monitoringbericht-2026-batteriespeicher-dominieren-zubau-steuerbarer-leistung-bundeskartellamt-sieht-chancen-fuer-mehr-wettbewerb-bei-strom-news40215 .
   Accessed 2026-12-09.
6. TransnetBW for the four ÜNB, "Abschluss des ersten Reifegradverfahrens: ÜNB vergeben bundesweit 54 neue
   Netzanschlüsse für Großverbraucher", 01.12.2026.
   https://www.transnetbw.de/de/newsroom/news/abschluss-des-ersten-reifegradverfahrens-uenb-vergeben-bundesweit-54-neue-netzanschlusse-fur-grossverbraucher .
   Accessed 2026-12-09.
7. SMARD, "Entwicklung der Nettonennleistung".
   https://www.smard.de/page/home/topic-article/211972/212382/entwicklung-der-nettonennleistung . Accessed 2026-12-09.
8. Bundesnetzagentur press release, "Bundesnetzagentur erlässt Festlegung HEDWIG zur Erhebung und
   Veröffentlichung von Energiemarktdaten", 27.11.2026.
   https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20261127_Hedwig.html .
   Accessed 2026-12-09.
