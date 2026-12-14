# Plan und Checkliste: Stand 2026-12-04

*Arbeitsdokument für das Projektteam, ergänzt um die Erklärung der letzten acht Commits. Alle Zahlen belegen
ihre Quelle; Hashes und Dateipfade stehen jeweils dabei.*

## 0a. Update 2026-12-14 (Arbeitsmaschine: Modell-Track und Website)

Der Dezember hat das Projekt um einen zweiten Bein erweitert. Der Deep-Learning-Track (D4 bis D10,
`docs/dl_plan.md`) und der PV-Track (Section 17 des Plans) liefen auf den Development-Folds und sind
reviewt (`docs/reviews/dl-pv-closure.md`, conditional sign-off, 0 Blocker). Das eine Fold-0-Scoring des
frozen D8r-Vergleichs lief einmal am 2026-12-12: bei 100 % Labels -0.038 Makro-F1 (inkonklusiv), bei 25 %
-0.124, Gradient Boosting besser (`results/dl/d8r_fold0_contrasts.csv`; Review
`docs/reviews/d8r-fold0-results.md` gültig). Fold 0 ist damit für diesen Vergleich verbraucht. Der
PV-Track: die Task-A-Stopp-Regel feuerte (AP >= 0.99), die Leakage-Audit fand nichts
(`docs/reviews/pv-leakage-audit.md`), die Lead-Readings sind unterstützt (L_C 2.8 Monate, 1.2 bis 3.7;
L_R als untere Schranke mindestens 3.6 Monate; `results/dl/pv_taskB_lead.csv`,
`pv_lead_diagnostics.csv`). Der PV-Fold-0-Runner ist gebaut und re-reviewt
(`src/bo/dl/pv_fold0.py`, `docs/reviews/pv-fold0-code.md`); die Requirements-Tabelle zeigt keinen
Daten-Blocker (`results/dl/pv_fold0_requirements.csv`), der Lauf wartet auf das 2027-01-01 Quota-Reset
und das dreistufige Go. Die Website wurde um den Modell-Track herum neu gebaut: neue Seite
`docs/dl-track.html`, `docs/index.html` mit Findings-Band und zwei Figuren, `docs/progress.html` mit drei
neuen Workstreams; Commit b86cb60 auf dem Backup-Branch, nicht gepusht. Alles Wartende für Albert steht
in `docs/morning_inputs.md` Abschnitt 0 (Stand 2026-12-14); die Entwürfe der beiden offenen Section-13-
Zeilen (DV-PV1 (e) Negatives und R2-m4) liegen in `docs/research/pv_fold0_prep_notes.md`. Suite grün auf
dieser Maschine: fast 1101 passed, 35 skipped, 4 xfailed; full 1124 passed, 37 skipped, 4 xfailed
(2026-12-14, `make test` und `make test-all`).

## 0. Update 2026-12-09 (Arbeitsmaschine)

Das Datenpaket liegt jetzt auf dieser Maschine, die Umgebung steht (uv installiert, Suite 795 passed,
2 skipped, 4 xfailed nach Wiederherstellung der Symlink-Struktur, `docs/STATUS.md` R.13), und das Gate ist
grün (82 von 82 Pass 1, 71 von 71 Pass 2). Der ai_v3-Pilotbatch `v2_batch_00` scheiterte aber an einem
harten Limit: das hier registrierte Modell erhält im Agent-Harness dieser Maschine keine Bild-Eingabe, kann
die Panels also nicht sehen, und hat alle 20 Items ehrlich mit „unsure" beantwortet. Nichts ist in den
Label-Store gelangt (0 ai_v3-Zeilen); der Versuch liegt unter
`data/processed/model_labeller_ai_v3_raw/invalid_attempt_2026-12-09/` (R.14). Entscheidung vom 09.12.:
**ai_v3 läuft wieder auf Alberts Maschine mit einem bildfähigen Modell**, eingetragen in Section 13 vor dem
ersten Label; der registrierte Fallback (Phase 4 auf ai_v2) bleibt Alberts Option. Solange hat diese Maschine:
das Analyse-Workbench `make analyse` gebaut (`src/bo/analysis/`, `app/analyse_app.py`, 31 Tests, R.15), die
Website-Unterseite `docs/progress.html` (Fortschritt und nächste Schritte, R.16) und den Entwurf der
Screen-Regel für den Stage-1-SCL-Pre-Screen (`docs/research/scan_screen_rule.md`, R.17) geliefert.

## 1. Wo wir gerade stehen, in drei Sätzen

Die Autor-Labels sind komplett (82 von 82 Pass 1, 71 von 71 benötigten Pass 2, 23 Blind-Repeats), damit existiert
die Evaluationswahrheit für jeden Fold-0-Messwert. Der Phase-4-Rehearsal zeigte, dass die Trainingslabels des
Modell-Labellers ai_v2 für die Batterie-Analysen zu dünn sind, deshalb ist der stärkere Labeller ai_v3
vorregistriert und ersetzt ai_v2 bedingungslos. Das Runbook `docs/runbook_ai_v3_phase4.md` legt die restliche
Phase 4 auf diese Maschine; alles ist dafür vorbereitet und verifiziert, es fehlt nur das private Datenpaket
`power_grid_processed_2026-12-03.tar` (1,8 GB), das von der Datenmaschine übertragen wird (privater Weg,
nie über GitHub, weil es Standortkoordinaten und Registry-Tabellen enthält).

## 2. Die letzten acht Commits im Überblick

| Hash | Autor | Datum | Thema | Umfang |
|---|---|---|---|---|
| `ae87b47` | albertisra | 2026-12-03 | Fold-0-Autor-Labels komplett; Alias für die Doppel-ID; Pass 2 nur ohne Lizenzrestriktion | 9 Dateien, +335 |
| `6754beb` | albertisra | 2026-12-03 | Merge meiner Label-UX 0.2.1; Sidebar zählt Fold 0 nach queue_id | 11 Dateien, +252 |
| `be25e23` | albertisra | 2026-12-03 | Rehearsal-Fixes; Agreement-Tabellen; ai_v3 vorregistriert | 8 Dateien, +207 |
| `d19deed` | albertisra | 2026-12-03 | Runbook für Max: ai_v3 und der einzelne Phase-4-Lauf | 27 Dateien, +726 |
| `e8b829a` | albertisra | 2026-12-04 | ai_v3-Code bereit: train_ai_v2-Sensitivität, Nicht-Schätzbar-Pfad, drei Rehearsal-Fixes | 15 Dateien, +280 |
| `7297f9c` | MBB | 2026-12-04 | Review-Modus: Fold-0-Gate und ID-Prefill (R.9) | 5 Dateien, +48 |
| `f00aaa9` | MBB | 2026-12-04 | Section 13: Modell des Labellers ai_v3 registriert, vor jedem Label | 2 Dateien, +2 |
| `10b9cca` | MBB | 2026-12-04 | Resume-Notizen: Runbook gestartet, wartet auf das Datenpaket | 3 Dateien, +22 |
| `18268f9` | albertisra | 2026-12-04 | Plan-3.5-Stoppregel: Minimum n >= 10 je Menge; kleinere Perfektwerte als small-sample markiert (Nachtrag; siehe Abschnitt 6, Punkt 2) | 6 Dateien, +45 |

## 3. Die letzten acht Commits im Detail

### `ae87b47` Fold-0 author labels complete; one author under two ids; restricted states need no pass 2
Albert hat alle 82 Fold-0-Standorte selbst gelabelt (Pass 1 überall, Pass 2 für die 71 Standorte mit nutzbarem,
unbeschränktem DOP, plus 23 Blind-Repeats). Seine ersten beiden Sites am 02.12. hatte er unter der ID „AI"
gelistet, alle weiteren unter „author"; dafür gibt es jetzt die Alias-Tabelle `data/labels/labeller_aliases.csv`
(`AI` auf `author`), die beim Lesen angewendet wird. Der zugehörige Section-13-Eintrag regelt die zwei doppelt
gelabelten Items: die frühere Zeile ist das Label, die spätere zählt als DOP-aufgeschlossener Blind-Repeat.
Zusätzlich wurde die Pass-2-Pflicht korrigiert: die 27 Items in lizenziell beschränkten Bundesländern (4 in
Fold 0, Mecklenburg-Vorpommern) bieten die App nie an, also verlangt das Gate sie auch nicht mehr.
*Bedeutung: Damit steht die menschliche Grundwahrheit für jeden H1-, H2- und H3-Messwert, und App, Zähler und
Gate rechnen wieder dasselbe.*

### `6754beb` Merge Max's labelling UX 0.2.1
Albert hat meine Labelling-UX-Arbeit (App 0.2.1: ID-Prefill mit Drift-Warnung, Fortschritt und Restzeit in der
Sidebar, Auto-Erkennung der Labeller-ID im Agreement-Lauf) in seinen Stand gemergt und die Sidebar-Zählung an
die Alias-Welt angepasst (gemeinsame `fold0_queue_ids` statt IDs pro Labeller). *Bedeutung: Eine einzige
Code-Linie; meine Werkzeuge funktionieren mit dem Alias-Mechanismus nachweislich zusammen.*

### `be25e23` Rehearsal fixes; agreement tables; pre-register model labeller ai_v3
Der erste Phase-4-Rehearsal auf den Entwicklungs-Folds blieb stehen: ai_v2 hat nur 17 Batterie-Standorte und 14
datierte Batterie-Baueinsätze gelabelt, die Timeline braucht aber 40; die Klassen-Übereinstimmung mit dem Autor
auf Fold 0 liegt bei 0,49 (Kappa 0,33; `results/labels/model_author_agreement.csv`). Zwei Folgefehler wurden
gefixt („unsure"-Items vor dem Fold-Check ausgeschlossen; Sensitivitäts-Refits mit einer Klasse werden als
nicht schätzbar vermerkt, nie aufgefüllt). Und das Entscheidende: **ai_v3 ist vorregistriert** (Section-13-Eintrag
2026-12-03): ein stärkerer Modell-Labeller kennzeichnet alle 410 Items, beide Pässe, unter dem ai_v2-Protokoll;
er ersetzt ai_v2 bedingungslos (das wird nicht mehr um entschieden, egal wie sein Agreement ausfällt);
ein Pilot-Batch misst zuerst die Kosten (Cost Stopp), ai_v2 bleibt nur als `train_ai_v2`-Sensitivität.
*Bedeutung: Das ist die vorregistrierte Weiche, die die komplette restliche Phase 4 definiert.*

### `d19deed` Runbook for Max: ai_v3 model labeller and the single Phase 4 run
Albert hat `docs/runbook_ai_v3_phase4.md` geschrieben (171 Zeilen, Schritte 0 bis 10) plus die Blind-Briefs
`BRIEF_P1.md`/`BRIEF_P2.md` und die 21 Batch-Listen unter `docs/workflow/model_labeller_ai_v3/batches/`.
Das Runbook regelt: Voraussetzungen (inklusive des privaten 1,8-GB-Datenpakets), die Modell-Registrierung vor
dem ersten Label, die Isolation des Labellers (nur Panels-Ordner, Brief und Batch; nur Lesen- und
Schreibwerkzeuge), die 21 Batches Pass 1 und danach Pass 2, die Sensitivitäten, Agreements und den Rehearsal,
den einzelnen registrierten `make phase4`-Lauf mit seinen Stopregeln (Leakage-Audit, Append-only-Log,
kein zweiter Versuch), den unabhängigen Review und den Bericht an den Autor.
*Bedeutung: Diese Maschine führt den Phase-4-Endspurt aus, mit allen Blindheits- und Sicherheitsregeln schriftlich.*

### `e8b829a` ai_v3 ready for the collaborator
Der fertige Code-Stand: `MODEL_LABELLER = "ai_v3"`, ai_v2 pensioniert (`src/bo/models/label_sources.py`); die
Sensitivität `train_ai_v2` gebaut (fit vor dem Freeze, einmal auf Fold 0 bewertet); der
Nicht-Schätzbar-Pfad für Timelines (zuerst räumlich-only, nichts wird aufgefüllt,
`phase4_timeline_not_estimable.csv`); drei Rehearsal-Bugs nach End-to-End-Trockenläufen behoben (Vorhersagen
decken jetzt jeden Standort der Fold-Tabelle; das HMM startet EM nicht mehr bei null Übergangswahrscheinlichkeiten,
was jede Timeline unfinittbar gemacht hatte; die S15-Variante passt neutrale Dynamik). Der komplette Pfad lief
auf einer Kopie des Stores durch und endete korrekt am vorregistrierten Leakage-Audit-Stopp. Ein bewusst
offengehaltener Punkt: die Stoppregel hat keine Mindest-Anzahl, das ist eine Methodenentscheidung des Autors.
*Bedeutung: Die Pipeline ist bewiesen lauffähig; ich muss beim echten Lauf nichts mehr reparieren.*

### `7297f9c` Registry review mode: fold-0 gate and the author id prefill (R.9)
Mein Fix aus der Konsumenten-Audit-Frage „wo könnte die ID oder die Fold-0-Welt hartkodiert sein?": Die
Review-App prefollte „author" (Alberts Zeilen lagen unter „AI") und sperrte den Review über die volle
410er-Runde, wäre also nach Abschluss von Fold 0 trotzdem gesperrt geblieben („328 Items ungelabelt", die
bewusst modellgelabelt sind). Neu: `bo.labelling.review.review_round_ids` sperrt über Fold 0, sobald die
Fold-Tabelle existiert, und fällt sonst fail-closed auf die ganze Runde zurück; der Prefill kommt aus dem Store.
Der eigentliche Schutz (Reveal-Lock pro Item und Labeller, Pass-2-Prüfung) ist unverändert. 3 Tests.
*Bedeutung: Der Post-Labelling-Review wird genau dann nutzbar, wenn der Plan es vorsieht.*

### `f00aaa9` Section 13: record the model of the labeller ai_v3 before any ai_v3 label
Runbook-Schritt 2, von mir ausgeführt: Der ai_v3-Modell-Eintrag im append-only-Abweichungslog, bevor irgendein
Label existiert. GLM 5.3 (B300) (Anbieter unibwm_ai_forge, Modell-ID glm-5.3-nvfp4), ein geerbtes Modell für
jeden Batch-Agenten und beide Pässe, auf der Kollaborator-Maschine; die Opus-Klasse aus Eintrag (b) steht hier
nicht zur Verfügung, was das Runbook ausdrücklich erlaubt, sofern es vorab steht. Der Hash wurde angehängt und
der Commit vor dem Labeln gepusht. *Bedeutung: Präregistrierungs-Integrität; die Modellwahl kann nach
Ergebnissen nicht mehr angepasst werden. Änderungen sind nur bis zum ersten Label möglich.*

### `10b9cca` Resume notes: runbook started, ai_v3 model recorded, waiting for the data bundle
Die Übergabedokumente auf den Stand des Tages: `docs/RESUME.md` (Runbook gestartet, Modell registriert,
wartet auf das Paket, meine Commits des Tages protokolliert), `docs/morning_inputs.md` (Fold-0-Labeln als
abgeschlossen markiert, Runbook als aktuelle Aufgabe), `docs/STATUS.md` (Zeile R.10).
*Bedeutung: Jede neue Session startet an der richtigen Stelle, auch ohne dieses Gespräch hier.*

## 4. Checkliste: was erledigt ist

- [x] Phasen 0 bis 2: Setup, Registry-Grundwahrheit, Bildpipelines; genehmigt (`docs/decisions_pending.md`)
- [x] Phase 3 Code: Features, Label-App (blind, tastaturgetrieben), Panel-Export, Label-Store-Schema
- [x] Phase 3 Labels, Modell-Seite: ai_v1 (pensioniert) und ai_v2 haben alle 410 Items blind gelabelt
- [x] Phase 3 Labels, Autor-Seite: **alle 82 Fold-0-Standorte** (Pass 1: 82, Pass 2: 71, Blind-Repeats: 23;
      Commit `ae87b47`; `make label-progress` bestätigt es)
- [x] Doppel-ID aufgelöst: Alias `AI` auf `author` mit Section-13-Eintrag (`6754beb`, `ae87b47`)
- [x] Agreement-Tabellen der Autor-Runde (`results/labels/relabel_agreement*.csv`,
      `model_author_agreement.csv` für ai_v2)
- [x] Phase-4-Code komplett: Gate, Detektoren, Timelines, Sensitivitäten, Guards; Rehearsal-Fixes
      (`e8b829a`); Leakage-Audit-Stop im Trockenlauf ausgelöst, wie vorgesehen
- [x] ai_v3 vorregistriert (Section-13-Einträge 2026-12-03) und das **Modell registriert vor jedem Label**
      (`f00aaa9`)
- [x] Runbook, Briefs und 21 Batch-Listen vorhanden; Batch-Audit: 410 eindeutige IDs, deckungsgleich mit der
      ai_v2-Abdeckung, alle 82 Fold-0-Items enthalten
- [x] Writer-Kommando im End-to-End-Trockenlauf verifiziert (schreibt, verweigert Panel-fremde Monate und
      Pass 2 ohne DOP-Panel; Pass 1 unveränderlich; Exit-Code 1 bei Ablehnungen)
- [x] Spätere Pipeline-Befehle verweigern ohne Daten sauber, bevor sie schreiben
      (`make dev-sensitivities`, `phase4 --rehearse`: brechen an `queue_round1.parquet` ab)
- [x] Umgebung: `uv sync --frozen` synchron (130 Pakete), Daten-Symlinks stehen, volle Suite grün
      (757 bestanden, 8 übersprungen, 4 xfailed; 2026-12-04)
- [x] Phase 5 Vorbereitung: Szenariomaschinerie (Dauern, Bestand mit recall-Korrektur, A14-Kalibrierung,
      Monte-Carlo, 7.5-Unsicherheitsschicht), Scan-Planer und Kostenmenü
      (`src/bo/scenarios/`, `src/bo/imagery/scan_plan.py`, `docs/research/scan_design_options.md`)
- [x] Phase 6 ausgeführt: Produktions-Kontrollen (Energy-Charts, CC BY 4.0), H5-Assoziation berechnet,
      Abbildungen gebaut; Ergebnis: kein Zusammenhang jenseits des gemeinsamen Trends
      (`results/market/association_note.md`)
- [x] Hygiene: CITATION.cff (Albert Israel, dann Maximilian Böck; Kontaktdaten zuletzt), NOTICE.md,
      README-Stufentabelle, `make all`, Publikations-Audits (`docs/reviews/publication-audit.md`)

## 5. Checkliste: was noch zu tun ist, in Reihenfolge

### Jetzt (Blocker)

- [ ] **Datenpaket übertragen**: `power_grid_processed_2026-12-03.tar` (1,8 GB) plus `.sha256` von der
      Datenmaschine, privater Weg, nie über das öffentliche GitHub-Repo (es enthält Standortkoordinaten
      und Registry-Tabellen); ablegen unter `~/Data/Power_Grid/`
- [ ] SHA-256 prüfen (`shasum -a 256 -c power_grid_processed_2026-12-03.tar.sha256`), entpacken nach
      `~/Data/Power_Grid/` (ergibt `processed/` mit Panels, Splits, Queue, Features, Registry-Tabelle,
      DOP-Usability-Tabelle)
- [ ] `make test-all` und `make lint` mit den jetzt aktiven datenabhängigen Tests; `make label-progress`
      muss zeigen: 82/82 Pass 1, 71/71 Pass 2, Gate noch nicht bereit (ai_v3 fehlt)

### ai_v3-Kennzeichnung (Runbook Abschnitte 3 bis 5)

- [ ] Panels isolieren: Kopie von `data/processed/label_panels/` nach außerhalb des Repos; Briefs mit
      ersetztem `<PANELS>`-Pfad und Batch-Listen dorthin; Agenten sehen nur diesen Ordner
- [ ] **Pilot-Batch `v2_batch_00`, Pass 1** (ein Agent, exakter Runbook-Prompt); Antworten in den
      Roh-Ordner (`data/processed/model_labeller_ai_v3_raw/`); schreiben mit
      `python -m bo.labelling.model_labels write --labeller ai_v3 --file ...`; abgelehnte Items im selben
      Batch korrigieren; Agenten-Report auf die Blindheits-Aussage prüfen
- [ ] **Kostenstopp (Section 13 (d))**: den Verbrauch von Batch 00 melden, hochgerechnet auf
      21 Batches und beide Pässe; dann die Zustimmung für die restlichen 20 Batches
- [ ] Batches 01 bis 20, Pass 1 (parallelisierbar); Pass 1 für alle 410 abschließen, bevor Pass 2 startet
- [ ] Pass 2 je Batch mit `BRIEF_P2.md` (Eingang: die Pass-1-Antwortdatei; Items ohne `pass2/panel.json`
      überspringen); schreiben; abgelehnte Items korrigieren
- [ ] `make dev-sensitivities` (die nur-Entwicklungs-Sensitivitäten auf den neuen Labels)

### Phase 4 abschließen (Runbook Abschnitte 7 bis 9)

- [ ] `make label-progress`: Gate bereit (ai_v3-Labels vollständig)
- [ ] `make relabel-agreement` (Autoren-Selbstkonsistenz, 23 Paare) **erst nach dem Entpacken**, weil ohne
      Fold-Tabelle die committete Block-Bootstrap-Version durch eine degradierte überschrieben würde
- [ ] `make model-author-agreement` (ai_v3 gegen den Autor, 82 Paare; keine Minimum-Verletzung)
- [ ] `python -m bo.models.phase4 --rehearse` so oft, bis er durchläuft (niemals Fold 0 berührend);
      jeder Code-Fix bekommt einen Test und eine STATUS-Zeile; jede Analyse-Änderung zuerst eine
      Section-13-Zeile
- [ ] Batterie-Zählungen im Rehearsal prüfen: datierte Entwicklungs-Starts gegen die 40 benötigten
- [ ] **Der eine registrierte Lauf: `make phase4`** (nie wiederholen, nie „zum Nachprügen" neu laufen;
      `results/timeline/fold0_runs.csv` ist append-only; nach Fehlern nur `--recover --reason`;
      Fold-0-Ergebnisse erst nach Abschluss ansehen)
- [ ] Bei `LeakageAuditStop`: Ausgaben unter Quarantäne, Leakage-Audit nach Plan 3.5, Befund nach
      `docs/reviews/phase-4.md`, Bericht an den Autor, bevor irgendetwas anderes läuft
- [ ] Unabhängiger Red-Team-Review (nur Ausgaben und Spezifikation) nach `docs/reviews/phase-4.md`
- [ ] Phase-4-Bericht im CLAUDE.md-Format (jede Zahl nennt ihre Ergebnisse-Datei); **Stopp und Bericht an
      den Autor; Phase 5 erst nach seiner Genehmigung**

### Phase 5 bis 8 (nach Genehmigung)

- [ ] Phase 5: Screen-Regel für Stufe 1 entwerfen und vor dem Lauf in Section 13 vorregistrieren;
      dann Stufe 1 des gewählten Designs fahren (gestufte Option D, entschieden 2026-12-04: nationaler
      SCL-Vor-Screen, projiziert 18,59 GB, innerhalb der 50-GB-Regel), das gemessene f bestimmen,
      Stufe 2 (Vierband der markierten Zellen) mit f entscheiden; die SC9-Ausgaben (`block_id`,
      Flächen-Tabelle) in den Timeline-Produzenten einspeisen, Szenarien mit den echten Dauer-Ziehungen
      rechnen, H4-Pipeline-Lücke
- [ ] Phase 6 abschließen: SMARD-Preislizenz-Prüfung schließen, bevor preissbezogene Zahlen veröffentlicht
      werden; H5-Notiz vom Autor gegenlesen lassen
- [ ] Phase 7: unabhängiger Review, dann das Paper (Autoren: Albert Israel, dann Maximilian Böck;
      Kontaktdaten ganz zuletzt; Motivation als Platzhalter für den Autor)
- [ ] Phase 8: Polish, letzter Publikations-Audit, geparkte Idee Projekt-Webseite (erst mit Ergebnissen)

## 6. Offene Projektentscheidungen (wir entscheiden gemeinsam)

1. **Phase-5-Designwahl: ENTSCHIEDEN 2026-12-04 (Team), gestufte Option D.** Stufe 1 zuerst: nationaler
   SCL-Vor-Screen über das 20-km-Raster auf Planetary Computer (gemessener Weg; projiziert 18,59 GB und
   2,5 h, innerhalb der 50-GB-Regel). Eine Screen-Regel wird vorher entworfen und vor dem Lauf in
   Section 13 vorregistriert; sie markiert Zellen und liefert ein gemessenes f. Stufe 2 (Vierband der
   markierten Zellen) wird erst mit dem gemessenen f entschieden. Das vollständige Kostenmenü bleibt zur
   Referenz in `docs/research/scan_design_options.md`; der Entscheid ist in `docs/decisions_pending.md`
   protokolliert. Offen bleibt die Hessen-Frage für einen späteren Track-B-Scan (Stufe 1 ist national).

   | Option | Umfang | GB (Spanne) | Passt in die Kappen? | Kauft |
   |---|---|---|---|---|
   | A | national, 12 Monate | 1.226 bis 1.770 | nein (25 bis 35 mal über 50 GB) | ganzer Track-A-Umfang |
   | B | 12 bis 13 offene DOP-Länder | 1.063 bis 1.638 | nein; einzeln nur Berlin und Bremen | Track-B-Umfang |
   | C | Piloten (Saarland gemessen 9,10; Berlin 3,05 bis 4,40; Bremen 1,32 bis 1,91) | 1,3 bis 162 | teils | gestaffelter Start mit Messung je Schritt |
   | D | Stufe 1: nationaler SCL-Screen 18,59 GB, 2,5 h; Stufe 2: Vierband der markierten Zellen | 18,59 plus f-Anteil | Stufe 1 ja (einzige nationale Zahl in der 50-GB-Regel); Stufe 2 nur wenn f unter etwa 2,8 bis 4,1 Prozent | macht die unbekannte Markierquote f messbar |
   | D+Stufe 2 | f = 0,05 bis 1,00 | 79,91 bis 1.788,76 | nein | nationaler Vierband-Screen |

   Mit der Wahl reisen drei offene Punkte: Hessen in den Track-B-Scan oder nicht (seine Orthophotos sind
   offen und kodiert, die 12-Länder-Liste des Briefs nennt es nicht); welcher SCL-Screen-Regel-Entwurf
   Stufe 1 auswertet (keine Regel existiert, f ist der Kostentreiber); und die Kachelgröße (10, 20 oder
   50 km; Planer-Flag, SP1). Die Skalierung ist linear von einem Staat und Jahr (gemessener Cross-Check:
   Projektion 13,14 GB gegen real 9,10 GB).
2. **Plan-3.5-Stoppregel: ENTSCHIEDEN 2026-12-04 (Autor, vor jedem ai_v3-Label in Section 13
   vorregistriert).** Die Stoppregel braucht jetzt n von mindestens 10 in jeder Menge; kleinere
   Perfektwerte wandern als small-sample-Flag (`stop_rule_small_n`) in die Metadatei, statt den Lauf zu
   stoppen (Commit `18268f9`, Section-13-Zeile vom 2026-12-04, Code in `src/bo/models/phase4.py`).
3. **Bestätigungen** in `docs/morning_inputs.md`: P1/P4-Zeitlinien-Kriterien, Label-Mapping, Phasen 1 und 2,
   H5-Ergebnis, Fresh-Clone-Testregel, „make test" auf „make test-all" in CLAUDE.md.
4. **SMARD-Preislizenz** (läuft extern als HEDWIG) vor jeder Veröffentlichung preissbezogener Zahlen.
5. **Weboberfläche am Ende: ENTSCHIEDEN 2026-12-04.** Das statische Gerüst steht jetzt in `docs/`
   (eine Seite, kein JavaScript, keine externen Anfragen; `docs/website-design.md` ist das Design-Briefing,
   `docs/website.md` die Füll- und Aktivierungsanleitung). Gefüllt wird es in Phase 7/8; der
   Pages-Schalter kommt später; preissabgeleitete Abbildungen bleiben draußen, bis die SMARD-Prüfung
   geschlossen ist.
6. **Git-LFS und die Datenübertragung: ENTSCHIEDEN 2026-12-04.** LFS ist für künftige, unverdächtige
   große Dateien aktiviert (`.gitattributes`: gif und mp4 unter `figures/` und `docs/assets/`);
   Datenpakete, Bild-Chips und alles mit Standortkoordinaten werden nie committet; das private Paket
   läuft außerhalb von GitHub zwischen den Maschinen (Runbook Abschnitt 1.2).

## 7. Weboberfläche am Ende (Gerüst gebaut 2026-12-04, liegt seit 2026-12-10 in `docs/`)

Ja, eine gehört ans Ende. Das statische Gerüst liegt seit dem 2026-12-10 in `docs/` (`index.html`,
`progress.html`, `screen-rule.html`, `styles.css`, `docs/.nojekyll`), im Vorbild von
`https://m-bsquared.github.io/CorvusGCS/` (klebrige Navigation, Hero mit Buttons, Faktenleiste,
nummerierter Workflow, Limitationen, Fußzeile), ohne JavaScript und ohne externe
Anfragen. Das Füllen mit Ergebnissen ist auf Phase 7/8 gelegt; die Pages-Aktivierung ist
Settings, Pages, Deploy from a branch, `main`, Ordner `/docs`
(`has_pages: false`, GitHub API, 2026-12-04; Anleitung in `docs/website.md`).

Was sie zeigen darf (Publikations-Audit-Regeln): Aggregate auf Bundesland-, Kreis- und Monatsebene,
Abbildungen ausschließlich aus `results/` und `figures/`, Szenariopfade, Lead-Time-Verteilung,
Methoden- und Limitationen-Abschnitte. Was niemals hineinkommt: Standortkoordinaten, Einzelsites außer
als Illustration aus öffentlichen Quellen, MV-abgeleitete Daten, Sicherheitsdetails.

Varianten (Entscheidung offen):

* **Statische GitHub-Pages-Seite** (im geparkten Plan vorgesehen): Gerüst kann vorab stehen
  (Struktur, Texte, nummerierter Workflow, Platzhalter für Abbildungen), gefüllt wird sie in Phase 7/8.
* **Zusätzlich ein interaktives Dashboard** (etwa Szenariopfade mit Zeit- oder Budgetreglern): mehr Arbeit,
  braucht fertige Ergebnisdaten, bleibt optional.
* **README und Paper genügen.**

## 8. Datenpaket und Git-LFS

Warum das Paket nicht über GitHub läuft (Runbook Abschnitt 1.2, wörtlich: „shared privately, never through
GitHub"): es enthält Standortkoordinaten und Registry-Tabellen; dieses Repo ist öffentlich (GitHub API,
2026-12-04: `visibility: public`), und die Publikations-Audits verbieten per-Site-Daten im Repository.
Dazu passt die Menge nicht in das freie GitHub-LFS-Kontingent (1 GB Speicher und 1 GB Bandbreite pro
Monat; das Paket ist 1,8 GB, jede Neuinstallation verbraucht die Monatsbandbreite), ein Bezahlen von
Data Packs verstieße gegen die Projektregel „nur freie Dienste".

Was bleibt (Varianten, Entscheidung offen):

* **Empfehlung**: privater Weg für das Paket (wie im Runbook vorgesehen: Laufwerk, Weblink mit Zugangscode
  o. ä. zwischen den Maschinen, SHA-256-Prüfung, Entpacken), und LFS im Repo nur für künftig anfallende,
  unverdächtige große Dateien aktivieren (etwa Abbildungen oder Animationen; niemals Muster, die zum
  Einchecken von Datenpaketen einladen).
* **Alternative**: ein zusätzliches privates GitHub-Repo nur für das Datenpaket mit LFS; technisch machbar
  (git-lfs 3.4.1 ist installiert), widerspricht aber dem Runbook-Wortlaut und der freien Kontingent-Regel;
  vor einer solchen Entscheidung gehört die Regel geändert und dokumentiert.
* **Minimal**: ganz auf LFS verzichten; das Paket läuft einmal privat hinüber, danach entsteht der Bedarf
  auf anderen Maschinen aus demselben Weg.

## 9. Bekannte Fußangeln und Sicherheitsregeln

* **`make relabel-agreement` nicht vor dem Entpacken ausführen**: ohne Fold-Tabelle degradiert das Werkzeug
  still auf den Site-Bootstrap und überschreibt die committete Block-Bootstrap-Tabelle.
* **Der Phase-4-Lauf ist einmalig**: kein zweiter Lauf, kein Vergleichslauf; Wiederholung nach einer
  Wertung muss als zweite Auswertung gemeldet werden.
* **Nicht zwischen ai_v2 und ai_v3 nach Agreement wählen**: die Wahl steht vorab fest (Section 13, (c)).
* **Kostenstopp ernst nehmen**: erst der Pilot-Batch, dann die Zustimmung für den Rest.
* **Blindheit wahren**: als Orchestrierer keine Label-Antworten (Autor oder ai_v2/ai_v3) lesen; die
  Labeller-Agenten sehen nur Panels, Brief und Batch.
* **Commit-Identität**: Commits dieser Maschine laufen unter dem M-BSquared-Profil (Noreply-Adresse), nie
  mit einer privaten E-Mail; gepusht wird nur nach ausdrücklichem Wort nach frischem Audit.

## 10. Wie es weitergeht

Ohne Personenaufteilung, der Reihe nach:

1. Das Datenpaket kommt über den privaten Weg auf diese Maschine (Abschnitt 8), SHA-256 wird geprüft und
   entpackt; `make test-all` und `make label-progress` bestätigen den Startzustand.
2. Der Pilot-Batch `v2_batch_00` läuft; sein Verbrauch wird gemeldet; danach steht das Wort zum Weiterlaufen
   (Kostenstopp nach Section 13 (d)).
3. Die 21 Batches Pass 1 und Pass 2, die Sensitivitäten, Agreements und der Rehearsal laufen der Reihe nach;
   danach der eine registrierte `make phase4`-Lauf, der unabhängige Review und der Phase-4-Bericht.
4. Parallel oder direkt danach: die restlichen Entscheidungen aus Abschnitt 6 (die Bestätigungen und
   die SMARD-Preislizenz); die großen Weichen sind seit dem 2026-12-04 gestellt (Phase 5 = gestufte
   Option D, Stoppregel-Minimum n >= 10, Website-Gerüst, LFS), sodass Phase 5 ohne Wartezeit anlaufen kann.
5. Phase 5 bis 8 wie in Abschnitt 5 gelistet; die Projektseite wird gefüllt, sobald Ergebnisse existieren.

*Quellen für alle Zahlen: `docs/RESUME.md`, `docs/STATUS.md` (Zeilen R.7 bis R.10, L.9, L.10),
`docs/analysis_plan.md` Section 13 (Einträge 2026-12-03 und 2026-12-04), `docs/runbook_ai_v3_phase4.md`,
`results/labels/`, `results/market/association_note.md`, `docs/research/scan_design_options.md`
(alle Scan-Kosten, Anker und Kappen), `results/imagery/scan_benchmark_saarland*.md`,
`make label-progress`, GitHub API (Repo-Sichtbarkeit, 2026-12-04).*
