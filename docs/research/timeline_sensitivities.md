# Timeline sensitivities S3, S15, S16 and S17: rules, adapter contract, Section 13 entry

Written 2026-11-20 by the changepoint-statistician. No label existed (`data/labels/` holds no label file). Only
synthetic series were used. `docs/analysis_plan.md` is not edited. The Section 13 entry in Section 4 is ready to
paste. Code: `src/bo/timeline/variants.py`. Tests: `tests/test_timeline_variants.py`. Assumptions T1 to T9 are in
`docs/assumptions.md` Part 14.

## 1. Rules the plan does not fix

Every variant is a one-factor refit (assumption M18). It keeps the frozen primary features, the standardisation
rule, the development fitting sites and months, the supervised MAP fit and, for Track B, the frozen DOP confusion
of the primary model.

| Variant | Sensitivity | Rule chosen here | Why |
|---|---|---|---|
| `s3_three_state` | S3 | States U, D, Co. D merges Cl and UC (label phases 1 and 2). D gets the exit prior Beta(1, 8), so 1/E[h] = 9 months, the sum of the A72 Cl and UC dwells (3 + 6). S is entry to D and E is entry to Co. S' is not defined and not reported. Track B: the DOP reading probability of D is the mixture of the Cl and UC probabilities with weights 1/3 and 2/3 (the A72 prior dwell shares) | This model drops Cl but keeps the definition of S (plan 2.3). Merging Cl into U would move S to the entry of structures, and S5 already covers that |
| `s3_skip_u_uc` | S3 | The four-state chain plus one edge from U to UC. From U the chain stays with 1 − h_0, goes to Cl with h_0 (1 − q) and goes to UC with h_0 q. q is the Beta(1, 1) posterior mean (n_skip + 1)/(n_U exits + 2). In training, adjacent U then UC labels count as a skip, not as a bridge | The Laplace rule keeps q off 0 and 1. It is the same smoothing as the DOP confusion (`timeline_hook.dop_confusion`) |
| `s3_erlang_uc` | S3 | UC is three sub-states in series with one tied emission. Each sub-state has the exit prior Beta(1, 1): mean dwell 2, total 6 months as in A72. The minimum UC dwell is 3 months. A labelled UC shorter than 3 months is bridged under the `hmm.split_labels` rule: one exit per chain state passed, counted from the most advanced reachable sub-state, and undetermined months inside the bridge dropped | This is the plan 6.3 wording "Erlang UC (3 sub-states)" with the A72 mean kept |
| `s3_student_t` | S3 | Diagonal Student-t emissions with 4 degrees of freedom (plan 6.3). The location prior N(0, 2²) and the squared-scale prior InvGamma(3, 2) are as in A73. Fit by ECM on the scale-mixture representation | The priors are unchanged, so only the tail weight changes |
| `s3_viterbi` | S3 | The primary model decoded by its Viterbi path. Event months follow `events.estimate_from_path` and have no credible interval | Plan 6.3 and A76 |
| `s15_pooled_emissions` | S15 | The emissions are fitted on the development sites of both technologies. Each site uses the phase labels of its own technology and the frozen feature set of the variant's technology. One standardiser covers the pooled rows. Transitions and the initial distribution come from the own technology only | "Pooled emissions" (plan 6.1) pools the emissions and nothing else |
| `s16_hazard_mid` | S16 | λ = 24·√2 = 33.94 months (hazard 0.0295 per month), the geometric midpoint of {12, 24, 48, 96}. β0, lag and τ are retuned over their 27-point grid with λ fixed, on the development folds, by the plan 4.4 objective J for BOCPD (`variants.tune_s16`). Ties go to the earlier grid point. The HMM is the primary | The grid doubles, so it is symmetric on the log scale. log λ is the natural scale for a hazard. The log-scale midpoint is both the median of the log grid and the midpoint of its ends (tested). The other parameters were tuned jointly with λ, so fixing λ calls for retuning them, not keeping values chosen under another λ |
| `s17_harmonic` | S17 | Every selected `*_yoy` feature is replaced by its level column, keeping the order and dropping duplicates. Each feature x becomes x − a sin(2πm/12) − b cos(2πm/12), where m is the calendar month and (a, b) come from least squares with an intercept. The fit runs per technology on the labelled-U months of the development fitting sites up to the fitting end month. A feature with fewer than 6 such months or fewer than 3 distinct calendar months stops the run. HMM and BOCPD use the frozen BOCPD configuration | This is A8's alternative to the year-over-year difference. U months carry the undisturbed seasonal cycle, and fitting there keeps construction level shifts out of the cycle. The amplitude is assumed common to all states (T8) |

Each variant reports these methods: S3 the HMM only; S15 and S17 the HMM and BOCPD (BOCPD segments labelled under
the variant emissions); S16 BOCPD only.

## 2. Synthetic software check (simulation diagnostic, not a site result)

`uv run python -m bo.timeline.variants` writes `results/timeline/sensitivity_variants_synthetic.csv`. It uses the
plan 6.4 generator at SNR 2 with 200 training and 200 test series per gap scenario. Seeds are `[SEED, 11, k]` and
`[SEED, 12, k]`, so the series differ from those in `simulation_checks.csv`. Shares with S and E both within
1 month:

* Primary four-state: 0.815, 0.685 and 0.590 (no gaps, 30 % random gaps, winter gaps).
* `s3_erlang_uc`: 0.820, 0.720 and 0.635.
* `s3_viterbi`: 0.780, 0.605 and 0.450.
* `s3_three_state`: 0.735, 0.605 and 0.520.

The generator draws UC durations of at least 3 months, which suits the Erlang structure. This check therefore shows
that the code works and is no evidence for any structure. The skip variant matches the primary because the
generator has no skips (fitted q = 0.00495 = 1/202).

## 3. Adapter contract for `phase4.run` (owner of the wiring: ml-engineer)

Status 2026-11-20: wired (`phase4.timeline_variants`). The four entries are `in_run` in
`bo.models.sensitivities.REGISTER`, and the test
`test_timeline_variants_run_in_the_single_fold0_run_from_frozen_components` covers them. The wiring follows the
steps below. Inside the timeline block of `phase4.run`, per track and technology:

1. Before the freeze, for S16 only:
   `cfg16, log16 = variants.tune_s16(lambda bc: th._inner_j(features, tgt[t], brackets[t][tech], folds, sites, replace(cfg, bocpd=bc), slot, spatial_only, method="bocpd"))`.
2. For each name in `variants.VARIANTS`, call
   `vf = variants.fit_variant(name, features, tgt[t], folds, sites_fit, tech, cfg.features, cfg.bocpd, track=t, end=None if spatial_only else DEV_LAST, std_last_month=f"{design.D_END:%Y-%m}", pooled_sites={k: dev sites of k in date_population}, bocpd_cfg=cfg16)`.
   Then freeze `vf.component()` with config `vf.as_dict()`.
3. On fold 0, call
   `det = variants.decode_variant(vf, features, ev_sites, extra_of=(lambda sid, ax: th._extra_emission(ft, slot0, sid, ax)) if t == "B" else None, event_names=evs)`
   and score it with `th.bracket_errors(det, eval_brackets[tech])`. Set `e["sensitivity"] = name` and append to
   `tl_err`. The output already carries `sensitivity`.
4. Flip the four register entries to `in_run`.

## 4. Section 13 entry, ready to paste

| Date | Section | Change | Reason | Results seen? |
|---|---|---|---|---|
| 2026-11-20 | 6.2, 6.3, 6.1, 11 | **Timeline sensitivity variants S3, S15, S16, S17.** Each is a one-factor refit of the frozen primary timeline (frozen features, development sites and months, supervised MAP), computed inside the single fold-0 run (`bo.timeline.variants`). S3: (i) three states U, D, Co with D = Cl and UC merged, exit prior Beta(1, 8), S = entry to D, S' not reported, Track B DOP probability of D = 1/3 Cl + 2/3 UC; (ii) U to UC skip with share q at its Beta(1, 1) posterior mean; (iii) Erlang UC with three tied sub-states, exit priors Beta(1, 1) each (mean total 6 months, minimum 3), labelled UC shorter than 3 months bridged as in `hmm.split_labels`; (iv) Student-t emissions with 4 df, A73 priors, ECM; (v) Viterbi decoding of the primary model. S15: emissions fitted on the development sites of both technologies with the own technology's features and a pooled standardiser, transitions and initial distribution from the own technology. S16: BOCPD lambda fixed at the geometric grid midpoint 24 sqrt(2) = 33.94 months, beta0, lag and tau retuned on the development folds by J over their 27-point grid. S17: year-over-year features replaced by their levels and every feature deseasonalised by a first-order annual harmonic fitted per technology on labelled-U development months up to the fitting end. S3 reports the HMM, S16 BOCPD, S15 and S17 both | plan Section 11 names these sensitivities without fixing their rules; the grid {12, 24, 48, 96} has no middle value and is symmetric in log lambda | no for labels and real data (`data/labels/` holds no label file); synthetic software check seen (`results/timeline/sensitivity_variants_synthetic.csv`) |
