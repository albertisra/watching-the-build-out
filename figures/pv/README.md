# PV track figures

All figures: development folds 1 to 4 only (fold 0 never loaded; spatial guard only, DLA2). Every quantity is detected (model output from imagery); registry dates are observed. Aggregates only, no site ids, no maps. Rebuild: `uv run python -m bo.figures.pv`.

| Figure | Source file(s) | Caption |
|---|---|---|
| `pv_fig1_taskA_recall_by_capacity.svg` / `.png` | `results/dl/pv_dev_taskA_by_group.csv` | Task A recall at the primary 5 % FPR threshold by capacity class, five arms, with 95 % intervals (exploratory, DV-PV1). |
| `pv_fig2_taskA_summary_by_population.svg` / `.png` | `results/dl/pv_dev_taskA_summary.csv` | Task A ROC AUC and AP lift per arm for five evaluation populations, with 95 % intervals. |
| `pv_fig3_taskB_timing_error.svg` / `.png` | `results/dl/pv_taskB_image.csv`, `results/dl/pv_dev_taskB_timing_tails.csv` | Task B step 1: median absolute error and share within 2 months for SC and PT at tau 0.5, struct and complete events (n = 29), with the share without items more than 24 months off and the count of early tails. |
| `pv_fig4_lead_over_registry.svg` / `.png` | `results/dl/pv_taskB_lead.csv`, `results/dl/pv_lead_diagnostics.csv`, `results/dl/pv_primary_readings.csv` | Median lead over the registry: L_C primary, L_R pre-registered as a lower bound with Holm p (no point estimate) and the exploratory conditional L_R median. |
| `pv_fig5_false_detections.svg` / `.png` | `results/dl/pv_dev_taskB_false_detections.csv` | Share of negatives and of registry-planned sites with a decoded PV month, by negative category. |
