# Blind-relabel agreement: definitions fixed for `results/labels/relabel_agreement.csv`

Code: `src/bo/labelling/relabel_agreement.py` (`make relabel-agreement`). Quantity type: observed (author labels).
Pairs are the first pass-1 label and the first blind relabel of one labeller and item. Plan 5 sets the metrics;
the choices below fill what it leaves open.

## Ready-to-paste entry for plan Section 13

| 2026-11-20 | 5 | **Blind-relabel agreement: minimum and open definitions.** (a) The agreement is computed only with at least 30 blind pairs (10 % of the 300 round 1 sites, plan 5); below that `make relabel-agreement` refuses and writes nothing. The plan 10 rule of no interval below n = 10 stays separate and applies per row. (b) Two equal special values (`before_series`, `after_series`, `not_visible`) count as identical and as within 1 month. (c) A dated month against a special value counts as a disagreement; the median absolute difference and the bracket overlap use dated pairs only, and a bracket is [earliest, latest], a point if none was set. (d) Presence kappa leaves out pairs where either answer is `unsure`; the six-way class kappa keeps them. (e) The linearly weighted phase kappa runs over the months spanned by the labelled months of the pair, padded by one month on each side, and skips months undetermined in either answer. `start_label` is the clear month, or the next visible event when clearing is `not_visible` (entry of 2026-11-19) | the plan gives no minimum number of pairs and does not say how special values, unsure answers and the phase window enter the agreement | no (`data/labels/` holds no label file) |
