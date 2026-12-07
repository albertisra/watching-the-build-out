# Projektüberblick: Watching the Build-out

*Arbeitsdokument für das Projektteam, geschrieben am 2026-12-04. Kein Publikationsartefakt;
publizierte Texte des Projekts bleiben englisch und folgen den Schreibregeln aus KICKOFF.md Abschnitt 8.
Alle Zahlen hier belegen ihre Quelle in Klammern.*

## 1. Was das Projekt in einem Satz macht

Es misst, ab wann großangelegte Batteriespeicher (ab 1 MW) und Freiflächen-Solarparks (ab 1 MWp) in Deutschland
aus kostenlosen Satellitenbildern sichtbar unter Bau sind, vergleicht das mit den offiziellen Eintragungen im
Marktstammdatenregister (MaStR) und rechnet aus dem beobachteten Bestand Zukunftsszenarien der Speicherkapazität.

## 2. Die Frage dahinter

Das MaStR trägt eine Anlage oft erst *nach* Baubeginn oder sogar nach Inbetriebnahme ein. Für Stromhändler und
Netzbetreiber wäre eine Satellitenzeitreihe wertvoll, die den Bau *früher* sieht. Das Projekt prüft, wie gut das
mit frei verfügbaren Daten geht, wie groß der Vorsprung vor dem Register ist (Lead Time) und wie groß die Lücke
zwischen der sichtbar im Bau befindlichen Kapazität und den Anschlusszusagen des BNetzA ist. Der Maßstab steht
in KICKOFF.md: Ein Fernerkundungswissenschaftler würde es nicht abtun, und ein Stromhändler hätte etwas davon.

## 3. Die zwei Datenspuren (Tracks)

* **Track A**: nur Sentinel-1 und Sentinel-2, ganz Deutschland, vollautomatisch. Das ist die billige, skalierbare
  Spur für die Entdeckung neuer Standorte (Discovery).
* **Track B**: Sentinel für den Zeitpunkt plus offene Landes-Luftbilder (DOP, 20 bis 40 cm) für Identität und
  Größe. Das ist die genaue Spur; Mecklenburg-Vorpommern ist wegen Lizenzbeschränkungen ausgeschlossen.
* Beide Spuren nutzen dieselben Teststandorte, dieselben räumlichen Blöcke und dieselben Metriken. Keine Spur
  ist der Ersatz der anderen; sie werden gepaart verglichen.

## 4. Die fünf Hypothesen (KICKOFF.md Abschnitt 2.3, unverändert)

* **H1 Detektierbarkeit**: Standorte oberhalb einer Größenschwelle sind mit nützlicher Precision und Recall
  erkennbar, getrennt für Track A und Track B, aufgeschlüsselt nach Technologie, Größe, Jahreszeit und Region.
* **H2 Phasen**: Jeder Standort durchläuft unterscheidbare Phasen (unberührt, geräumt, im Bau, fertig), die aus
  Bildzeitreihen mit Change-Point- oder HMM-Ansätzen rekonstruierbar sind.
* **H3 Lead Time**: Der satellitär erkannte Baubeginn liegt *vor* den MaStR-Anmelde- und Inbetriebnahmedaten um
  eine messbare Zeit; ihre Verteilung wird geschätzt.
* **H4 Pipeline-Lücke**: Die zu einem Zeitpunkt sichtbar im Bau befindliche Kapazität ist deutlich kleiner als
  die Kapazität mit Anschlusszusagen; die Lücke wird pro Jahr mit Unsicherheit quantifiziert.
* **H5 Marktlink (illustrativ)**: Wachstum der Speicherkapazität geht mit engeren täglichen Preis spreads
  einher; beschreibend, ohne Kausalität.

## 5. Wie die Pipeline funktioniert

Von der Registrierung zum Szenario, mit den Make-Zielen in Klammern (`Makefile`, `README.md`):

1. **Registrier-Grundwahrheit** (`make registry`): MaStR-Stammdaten werden zu einer Standorttabelle
   (beobachtete Größen: Anmeldedaten, Status, Kapazität). Daraus entsteht die Runde-1-Warteschlange aus
   410 Testflächen: 82 Fold-0-Teststandorte plus 328 Entwicklungsflächen, zusammengesetzt aus Positiven
   (Batterie, PV) und harten und zufälligen Negativen.
2. **Bilddaten** (`make chips-s1`, `chips-s2`, DOP): Sentinel-1/2-Chips je Fläche (Earth Engine bzw. freie
   Quoten) und offene DOP-Chips der Länder. Alles über ein Cache-Speicher-Layout unter `data/chips/`.
3. **Features** (`make features`): spektrale und radarbasierte Indizes, Cloud-Maskierung, Monatsstacks
   (`results/features/`).
4. **Labels** (`make label`, `export-panels`, `label-progress`): Die Label-App (Streamlit, blind,
   tastaturgetrieben) zeigt die Bildzeitreihe; der Autor (Albert) vergibt Klasse (Batterie, PV, beides,
   anderes, keines, unsicher), Ereignismonate (Räumung, Strukturen, fertig) und im Pass 2 die DOP-Bestätigung.
   Die Panels werden für einen Modell-Labeller exportiert; die Modelle ai_v1/ai_v2 haben blind gelabelt, ai_v3
   ist vorregistriert und läuft gerade (siehe Plan-Datei).
5. **Detektion und Zeitreihen** (`make phase4`, der eine registrierte Lauf): Detektoren (Track A und B) und
   HMM-Timelines werden auf den Entwicklungs-Folds trainiert und einmal auf Fold 0 gegen die Autor-Labels
   bewertet. Räumliche Block-Kreuzvalidierung und ein 12-Monate-Zeitholdout verhindern Leckage; ein
   Leakage-Audit hält verdächtig gute Ergebnisse an.
6. **Discovery und Szenarien** (`make scan-plan`, `scenarios`): ein nationaler Scan-Plan (Kachelraster,
   Kosten aus gemessenen Ankern, harte Budgetstopps) und die Szenariomaschinerie (Dauern, Bestand mit
   Korrektur der recall-Lücke, A14-Kalibrierung, Monte-Carlo-Pfade, komplette 7.5-Unsicherheitsschicht).
7. **Marktlink** (`make market`, `market-link`, `figures-market`): Produktions- und Preiskontrollen von
   Energy-Charts (CC BY 4.0), der vorregistrierte H5-Vergleich und beschreibende Abbildungen.

### Das Programm als Bild

Derselbe Ablauf als Flussdiagramm (rendert auf GitHub; Quelle der Zahlen: Warteschlange 410 Flächen,
davon 82 Fold-0, `make label-progress` und `docs/RESUME.md`):

```mermaid
flowchart TD
    MASTR["MaStR-Register<br/>(Anlagen, Termine, Kapazität; beobachtet)"]
    S12["Sentinel-1 / Sentinel-2<br/>(Copernicus, frei)"]
    DOP["Offene Landes-Luftbilder<br/>(DOP, 20 bis 40 cm; ohne MV)"]
    BNETZA["BNetzA-Anschlusszusagen<br/>(CC BY 4.0)"]
    EC["Energy-Charts<br/>(Erzeugung und Preise, CC BY 4.0)"]

    REG["Registry-Standorttabelle<br/>make registry"]
    QUEUE["Runde-1-Warteschlange<br/>410 Flächen: 82 Fold-0-Test + 328 Entwicklung"]
    CHIPS["Bild-Chips S1, S2, DOP<br/>make chips-s1, chips-s2, DOP-Download"]
    FEAT["Physik-Features, Monatsstacks<br/>make features"]
    LAB["Autor-Labels<br/>82 Fold-0-Standorte, blind in der App"]
    AI["Modell-Labels ai_v3<br/>410 Flächen, blind über Panels"]
    DET["Detektoren Track A und B<br/>plus HMM-Timelines<br/>Training auf Entwicklungs-Folds"]
    P4["Der eine registrierte Lauf<br/>make phase4"]
    SCAN["Discovery-Scan<br/>(Designwahl offen)"]
    SCEN["Szenarien<br/>Dauern, Bestand, Monte-Carlo<br/>make scenarios"]
    PAPER["Review, Paper, Projektseite<br/>(Phase 7 und 8)"]

    H1["H1 Detektierbarkeit"]
    H2["H2 Phasen"]
    H3["H3 Lead Time"]
    H4["H4 Pipeline-Lücke"]
    H5["H5 Marktlink (beschreibend)"]

    GUARD["Schutzmechanismen: blindes Labeln, räumliche Block-Kreuzvalidierung,<br/>12-Monate-Zeitholdout, Leakage-Audit mit Stopp, einmaliger Fold-0-Lauf, append-only-Abweichungslog"]

    MASTR --> REG --> QUEUE
    S12 --> CHIPS
    DOP --> CHIPS
    QUEUE --> CHIPS
    CHIPS --> FEAT
    CHIPS --> LAB
    CHIPS --> AI
    FEAT --> DET
    AI -->|"Trainingslabels"| DET
    LAB -->|"Evaluationswahrheit Fold 0"| P4
    DET --> P4
    P4 --> H1
    P4 --> H2
    P4 -.->|"konstruierte Termine"| H3
    MASTR -.->|"Registerdaten nie Eingang,<br/>nur nachträglicher Vergleich"| H3
    SCAN --> SCEN
    P4 -->|"Dauer-Ziehungen"| SCEN
    SCEN --> H4
    BNETZA --> H4
    SCEN --> H5
    EC --> H5
    H1 --> PAPER
    H4 --> PAPER
    H5 --> PAPER
    GUARD -.-> LAB
    GUARD -.-> AI
    GUARD -.-> DET
    GUARD -.-> P4

    classDef ergebnis fill:#e8f0fe,stroke:#5f7dbf;
    class H1,H2,H3,H4,H5 ergebnis;
    classDef schutz fill:#fff3e0,stroke:#c98a4b,stroke-dasharray: 4 3;
    class GUARD schutz;
```

*Gelesen von links nach rechts: Register- und Bilddaten werden zu einer Warteschlange, Chips und Features;
Mensch und Modell kennzeichnen blind; Detektoren und Timelines werden auf den Entwicklungsflächen trainiert
und einmal auf Fold 0 gegen die Autor-Labels bewertet (H1 bis H3); der Discovery-Scan liefert Kandidatenflächen,
die Szenarien rechnen aus den gemessenen Bauzeiten Bestandspfade (H4 gegen die BNetzA-Zusagen, H5 beschreibend
gegen Marktdaten). Die Schutzmechanismen gelten überall dort, wo Ergebnisse entstehen.*


## 6. Wer daran arbeitet und wo

Das Projekt ist die gemeinsame Arbeit von **Albert Israel und Maximilian Böck** (bei Publikationen:
Albert Israel zuerst, Maximilian Böck als zweiter Autor; Kontaktdaten werden bewusst nirgends
hinterlegt und ganz zuletzt eingetragen). Wir entscheiden offen im Team; die Projekt-Dokumente
führen Entwürfe und Entscheidungen mit (`docs/decisions_pending.md`, Section 13 des Analyseplans).

* **Maschinen**: die Datenmaschine (alle schweren Daten: Registry-Export, Bild-Chips, Features,
  Fold-Tabelle, Label-App-Betrieb) und diese Arbeitsmaschine (Repo plus Symlinks auf
  `~/Data/Power_Grid/`; führt nach dem Runbook die ai_v3-Kennzeichnung und den einzelnen
  Phase-4-Lauf aus).
* **Agenten** (kein Gedächtnis zwischen Sessions) arbeiten nach dem Orchestrierungsmodell aus
  CLAUDE.md: kurze, in sich geschlossene Aufträge, Kommunikation über Dateien, der Red-Team-Reviewer
  sieht nur Ausgaben und Spezifikation. Der Modell-Labeller ai_v3 ist ein solcher Agent und
  kennzeichnet blind.

## 7. Wo das Projekt steht (Phasen 0 bis 8)

| Phase | Inhalt | Stand (2026-12-04) |
|---|---|---|
| 0 | Setup, Recherche-Brief | **fertig und genehmigt** |
| 1 | Registry-Grundwahrheit | **fertig und genehmigt**; BNetzA-Zusagestatistik ergänzt (2026-11-30) |
| 2 | Bildpipelines (S1, S2, DOP) | **fertig und genehmigt**; DOP-Chips der offenen Länder liegen, MV ungenutzt |
| 3 | Features, Label-App, Labels | **fertig**: Autor-Labels komplett (82 Pass 1, 71 Pass 2, 23 Blind-Repeats; Commits `ae87b47`, `be25e23`); Modell-Labels ai_v2 existieren, ai_v3 läuft gerade |
| 4 | Detektion und Timelines, MVP | **Code fertig, verifiziert, noch nicht gelaufen**: Rehearsal zeigte zu dünne ai_v2-Labels; ai_v3 vorregistriert; der eine registrierte Lauf wartet auf ai_v3 (Runbook) |
| 5 | Discovery-Scan, Szenarien | **Vorbereitung fertig**: Szenariomaschinerie komplett, Scan-Planer mit Kostenmenü; braucht die Designwahl des Autors und die Dauer-Ziehungen aus Phase 4 |
| 6 | Marktlink | **ausgeführt**: H5 ohne Zusammenhang jenseits des gemeinsamen Trends (alle 95%-Intervalle spannen null; `results/market/association_note.md`); SMARD-Preislizenz-Prüfung vor Publikation offen |
| 7 | Review, Paper | **nicht begonnen**; braucht Phase-4/5-Ergebnisse |
| 8 | Polish | **teilweise vorweggenommen**: CITATION.cff, NOTICE.md, README-Stufentabelle, `make all`; Rest braucht Ergebnisse |

Teststand auf dieser Maschine: 757 bestanden, 8 übersprungen, 4 xfailed, ruff sauber (2026-12-04, volle Suite).

## 8. Die wichtigsten Regeln im Kurzüberblick (aus CLAUDE.md)

* **Keine erfundenen Zahlen**: Jede Zahl belegt ihre Datei im Repo.
* **Blindheit**: Kennzeichnung und Zeitreihen nutzen niemals Registerdaten als Eingang; der Modell-Labeller
  sieht nur seine Panels und seinen Brief; Label-Antworten werden von keinem Werkzeug vor dem Ende gezeigt.
* **Leakage-Schutz**: räumliche Blöcke (etwa 50 km), 12-Monate-Zeitholdout, ein Standort nie in Training und
  Test; Kreislauf- und Verlustgefahr wird vom Code verweigert, nicht nur dokumentiert.
* **Eine Phase nach der anderen**, Bericht im festen Format, weiter erst nach Genehmigung des Autors.
* **Kosten**: nur freie Kontingente; Stopp vor Quota-Überschreitungen und Downloads über 50 GB.
* **Verantwortungsvoller Umfang**: nur kommerzielle Großanlagen, Aggregate in Veröffentlichungen, keine
  sicherheitsrelevanten Standortdetails, keine Ziel-Listen-Kombinationen mit Netztopologie.
* **Section 13** des Analyseplans (`docs/analysis_plan.md`) ist das append-only-Abweichungslog; jede Zeile
  wird gehasht (`results/timeline/analysis_plan_deviation_hashes.csv`).

*Verwandte Dateien: `KICKOFF.md` (Spezifikation, unantastbar), `docs/RESUME.md` (Einsprungpunkt je Session),
`docs/STATUS.md` (detailliertes Log), `docs/runbook_ai_v3_phase4.md` (aktuelle Aufgabe),
`docs/PLAN_AND_CHECKLIST.md` (Plan, Checkliste, Commit-Erklärungen).*
