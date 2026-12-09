# SMARD wholesale price licence recheck

Internal research note. Date: 2026-12-09. Author: literature-scout.

Scope: refresh of the public facts on the licence for publishing wholesale electricity price
data (day-ahead, DE-LU) from SMARD and the Bundesnetzagentur. Read-only checks of public terms
and news pages, plus one live Energy-Charts API call. No bulk downloads, no scraping. This note
refreshes the public facts. It does not close the author's legal review and gives no legal
advice.

Method caveat: page quotes below were fetched as markdown and appear verbatim. PDFs on the
Bundesnetzagentur site came back as unreadable binary to the fetch tool and were not read; where
a PDF is cited from a search snippet only, it is tagged SECONDARY.

## 1. What the repository records today

`docs/research/market_data.md` (retrieved 2026-11-12) holds the current record; the SMARD rows
are 19 to 21:

- Row 19: SMARD market data licence is "Creative Commons Namensnennung 4.0 International
  (CC BY 4.0)", the credit line is "Bundesnetzagentur | SMARD.de", and downloaded data may be
  used in parts, combined and changed.
- Row 20: SMARD states that legal licensing questions for wholesale prices are being examined in
  the HEDWIG proceedings and that a new data use concept is in preparation.
- Row 21: SMARD site content is under CC BY-ND, with the page text saying 4.0 and the badge
  saying 3.0 (inconsistent on the page itself).

`NOTICE.md` credits price data to Energy-Charts (Fraunhofer ISE) and SMARD under CC BY 4.0 and
records that the licensing of wholesale prices on SMARD is under review by the provider and is
rechecked before any publication of results. `docs/morning_inputs.md` item 3 records the same
gate: "SMARD price licence: under legal review. Recheck before publication."

## 2. What the public pages say today (access date 2026-12-09)

F1. VERIFIED. https://www.smard.de/home/datennutzung (German data use page), accessed
2026-12-09. The page opens: "Die auf dieser Plattform veröffentlichten Daten gelten gemäß
§ 111d EnWG als für die Öffentlichkeit zur freien Verfügung und Verwendung bereitgestellt.
Hierfür können die Daten kostenfrei heruntergeladen und gespeichert werden."

F2. VERIFIED. Same page. "Daher stehen alle Daten, die im Bereich Marktdaten visualisieren
veröffentlicht werden, unter einer Creative Commons Namensnennung 4.0 International Lizenz.
Das Gleiche gilt für die Marktdaten, die im Bereich Daten herunterladen zum Download größerer
Zeitreihen zur Verfügung stehen." The permission bullets state: "die Daten dürfen Sie unter
Nennung der Quelle in beliebigen Medien und Formaten teilen und vervielfältigen. Als
Namensnennung ist "Bundesnetzagentur | SMARD.de" zu verwenden" and "heruntergeladene Daten
dürfen in Teilen genutzt, zusammengefügt und verändert werden".

F3. VERIFIED. Same page. The wholesale price caveat is still there, in the wording the repo
recorded on 2026-11-12: "Wir überprüfen rechtliche Fragen zur Lizenzierung der
Großhandelspreise derzeit umfassend im Rahmen des aktuellen Festlegungsverfahrens HEDWIG."
followed by "Wir sind bestrebt hierzu ein neues Konzept aufzustellen." The page links the
caveat to https://www.bundesnetzagentur.de/1067894.

F4. VERIFIED. https://www.smard.de/en/datennutzung (English data use page), accessed
2026-12-09. "We are currently conducting a thorough examination of legal licensing issues
relating to wholesale prices as part of the ongoing HEDWIG determination proceedings." and
"We are aiming to develop a new concept for the use of the data." The page also states: "Data
under a CC BY 4.0 licence may be shared, redistributed and adapted as long as appropriate
credit is given. Data from the website www.smard.de should be attributed to
"Bundesnetzagentur | SMARD.de"."

F5. VERIFIED. https://www.smard.de/en/downloadcenter/download-market-data/, accessed
2026-12-09. "Under the CC BY 4.0 licence, data from SMARD can be downloaded, stored and used
free of charge." The page links to the data use page for details.

F6. VERIFIED. https://www.smard.de/home/impressum, accessed 2026-12-09. Site content licence
text: "Die Inhalte des Internetauftritts stehen, soweit nicht anders gekennzeichnet, unter der
Creative Commons Namensnennung-Keine Bearbeitung 4.0 Deutschland Lizenz" while the badge
image on the same page is labelled "Creative Commons Namensnennung-Keine Bearbeitung 3.0
Deutschland Lizenz". The inconsistency recorded in repo row 21 persists. The imprint also
states that use of the data shown on SMARD follows the data use notes and that "Alle darüber
hinausgehenden Handlungen bedürfen einer vorherigen schriftlichen Zustimmung der
Bundesnetzagentur."

F7. VERIFIED. https://www.bundesnetzagentur.de/1067894 (HEDWIG proceeding page, page footer
"Stand: 27.11.2026"), accessed 2026-12-09. "Nach Auswertung der eingegangenen Stellungnahmen
zum Festlegungsentwurf hat die Bundesnetzagentur folgende Festlegung erlassen", followed by
the download links "Festlegung HEDWIG" and "Anhang Datenerhebungen". The consultation on the
draft closed on "13. Mai 2026 (Eingang)"; statements were submitted by EEX, EPEX SPOT, EFET
Deutschland, BDEW, Fraunhofer ISE, RWE Supply & Trading and others. The page further states:
"Die erhobenen Daten sollen überwiegend auf einer nationalen Transparenzplattform veröffentlicht
werden, um der interessierten Öffentlichkeit einen möglichst vollständigen Überblick über das
Geschehen am Energiemarkt zu bieten." The page contains no licence terms for wholesale prices.

F8. VERIFIED. https://bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20261127_Hedwig.html
(press release, dated 27.11.2026), accessed 2026-12-09. "Die Bundesnetzagentur hat heute eine
Festlegung für die Erhebung und Veröffentlichung von Energiemarktdaten (HEDWIG) veröffentlicht."
The release says the determination addresses "Energieversorgungsunternehmen, Betreiber von
Erzeugungsanlagen und Gas- und Wasserstoffspeichern sowie Energiegroßhandelsbörsen" and that
"Die Bundesnetzagentur veröffentlicht ausgewählte Daten auf der überarbeiteten Transparenzplattform
SMARD." The release states no licence for the data to be published.

F9. UNVERIFIED. The content of the HEDWIG determination itself ("Festlegung HEDWIG" PDF, "Anhang
Datenerhebungen" PDF, Eckpunktepapier PDF, Hintergrundpapier PDF). Blocked: the fetch tool
cannot process application/pdf files, so any licence or publication rules that the determination
may contain for wholesale prices could not be read. Note that the SMARD data use page (F3) still
calls the HEDWIG proceedings "aktuell" (ongoing) as of 2026-12-09 even though the determination
was issued on 27.11.2026 (F7, F8); the pages do not say whether the wholesale price licensing
examination ended with the determination or continues.

F10. SECONDARY. The reworked SMARD platform is announced for summer 2027. A search snippet of the
official background paper
(https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/Hedwig_111g/_DL/HEDWIG_Hintergrundpapier.pdf?__blob=publicationFile&v=6)
shows the fragments "die ab Sommer 2027" and "in grundlegend modernisierter und erweiterter
Form"; the PDF itself was not readable and the snippet sentence is truncated. Secondary reporting
on the determination and the planned platform:
https://netz-trends.de/hedwig-energiemarktdaten-bundesnetzagentur-november-2026.

F11. SECONDARY. The SMARD user manual (November 2026 edition) repeats the data use wording
including the HEDWIG wholesale price caveat, per a search snippet of
https://smard.de/resource/blob/222172/74900f67be28231c3e04eb42eff02907/20261112-handbuch-november26-data.pdf.
The PDF was not directly readable.

F12. VERIFIED. Live Energy-Charts API call, one single request, 2026-12-09:
https://api.energy-charts.info/v2/price?bzn=DE-LU&start=2026-12-01&end=2026-12-01. The response
carries the field "license" with the value "CC BY 4.0
(creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de". This matches repo row 6
of `docs/research/market_data.md`, which recorded the same string from the v1 field
`license_info`. The v2 response schema differs from the recorded v1 structure (top level fields
include schema_version, timezone, resolution, series, data), but the licence value is unchanged.
Energy-Charts still redistributes DE-LU day-ahead prices with SMARD attribution under CC BY 4.0
today.

## 3. What this means for the publication gate

Plain statement, quoting the terms only:

- The wholesale price caveat on the SMARD data use page is unchanged today (F3, F4). No new
  licence terms for wholesale prices have been published, and the new data use concept is still
  announced only as an aim.
- The procedural facts moved since the 2026-11-12 record: the Bundesnetzagentur issued the HEDWIG
  determination on 27.11.2026 (F7, F8). Neither the proceeding page nor the press release states
  the licence under which wholesale prices may be published, and the determination PDF could not
  be read here (F9).
- Therefore the gate recorded in `docs/morning_inputs.md` item 3 stands: the price derived
  figures (daily spread figures and the descriptive H5 association figures) are not published
  until the author's legal review closes. This note does not close that review.
- The attribution line recorded in the repo ("Bundesnetzagentur | SMARD.de", CC BY 4.0, via
  Energy-Charts.info) still matches what the Energy-Charts API returns (F12), so no change to
  `NOTICE.md` follows from this recheck. No existing file was modified for this note.
- For the next recheck: read the HEDWIG "Festlegung" and "Anhang Datenerhebungen" PDFs with a
  PDF capable reader, and watch the SMARD data use page for the announced new concept. The
  reworked platform is reported to go live in summer 2027 (F10, SECONDARY).

## 4. Addendum (orchestrator, 2026-12-09): the determination PDFs read

The two PDFs named in F9 were downloaded from the proceeding page (F7) and read with `pdftotext` on
2026-12-09. Both are public regulatory documents of the Bundesnetzagentur; quotes below are verbatim with
their paragraph or page numbers. This closes the UNVERIFIED tag of F9 for the licence question.

- F13. VERIFIED. Festlegung HEDWIG, Randnummer 415 (page 107): "Die veröffentlichten Daten werden durch
  geeignete Lizenzrechte gegen unbefugte Nutzungen geschützt sein. Eine Nutzung zu Gemeinwohlzwecken wie
  Forschung und Pressearbeit soll dabei möglich sein. Die Veröffentlichung wird unter einer offenen Lizenz
  erfolgen, die auch eine uneingeschränkte Weiternutzung der Daten ermöglichen wird."
- F14. VERIFIED. Festlegung HEDWIG, Randnummer 417 (page 109): "Daher ist es nur durch eine Veröffentlichung
  unter einer freien Lizenz etwa Forschung und Presse rechtssicher möglich, die veröffentlichten Daten
  aufzubereiten und zu analysieren und die Ergebnisse wiederum zu veröffentlichen." and "Die konkreten
  Lizenzbedingungen werden auf der nationalen Transparenzplattform hinterlegt werden."
- F15. VERIFIED. The wholesale prices are part of the mandated collections: the Anhang lists "Strom
  Spotmarkt – Preise und Volumen Day-Ahead Auktion" (section 5.4, 15-minute values for Germany) and the
  intraday counterpart, with publication at PT15M resolution for Germany and no time delay (Anhang,
  chapter 6, publication table rows 5.4.1 and 5.4.2). The Festlegung rejected the exchanges' objection
  that their own websites suffice, because those publish only for a limited time (Randnummern 373 to 375).
- F16. VERIFIED. The licence direction is written for the national transparency platform under
  section 111g EnWG, that is the reworked SMARD platform; the Festlegung names no concrete licence and no
  date for the terms being deposited (F13, F14). The current SMARD data use page still carries the
  "ongoing examination" caveat today (F3, F4), and the reworked platform is reported for summer 2027
  (F10, SECONDARY).

Reading for the project gate (facts only, no legal advice): the regulator's determination now states in
its own reasoning that the platform data, wholesale prices included, will be published under an open
licence allowing unrestricted reuse, with research named explicitly as a protected use; the concrete
licence terms are not yet published. The author's legal review has the Festlegung as primary material;
the gate of `docs/morning_inputs.md` item 3 stands until that review closes. The project's own price
source, Energy-Charts, redistributes the day-ahead series under CC BY 4.0 with SMARD attribution today
(F12), which is unchanged.

Sources for this addendum (accessed 2026-12-09):

11. Festlegung HEDWIG (PDF, 143 pages), Randnummern 373 to 375, 415 to 418,
    https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/Hedwig_111g/_DL/HEDWIG_Festlegung.pdf
12. Anhang Datenerhebungen (PDF), sections 5.4 and chapter 6,
    https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/Hedwig_111g/_DL/HEDWIG_Anhang_Datenerhebungen.pdf

## Sources of sections 1 to 3 (all accessed 2026-12-09)

1. SMARD Datennutzung (DE), https://www.smard.de/home/datennutzung
2. SMARD Data use (EN), https://www.smard.de/en/datennutzung
3. SMARD download centre (EN), https://www.smard.de/en/downloadcenter/download-market-data/
4. SMARD Impressum, https://www.smard.de/home/impressum
5. BNetzA HEDWIG proceeding page, https://www.bundesnetzagentur.de/1067894
6. BNetzA press release of 27.11.2026,
   https://bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20261127_Hedwig.html
7. Energy-Charts API v2 /price live call (DE-LU, 2026-12-01),
   https://api.energy-charts.info/v2/price?bzn=DE-LU&start=2026-12-01&end=2026-12-01
8. Secondary: BNetzA HEDWIG background paper PDF (search snippet only), see F10
9. Secondary: SMARD user manual November 2026 PDF (search snippet only), see F11
10. Secondary: netz-trends.de summary, see F10
