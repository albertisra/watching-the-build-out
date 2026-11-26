# fold0_runs_test_artefacts_2026-11-20.csv

Every row of this file was written by the test suite (`tests/test_phase4.py`, `make test-all`) on 2026-11-20,
before any label existed. `data/labels/` held no label file, and the labels hash
`e3b0c442...b855` is the SHA-256 of the empty store. Each attempt is a `started` row followed by a `refused` row
(`InsufficientLabelsError`). No attempt reached the freeze or fold 0. The rows are kept unchanged (review r3 n12), except that on 2026-11-26
the absolute path of the local repository in the message column was replaced by `<repo>/` before publication.
The file was renamed from `fold0_runs.csv`, and the registered run log `results/timeline/fold0_runs.csv` starts
empty. Since then, the tests write to temporary logs only, and `tests/conftest.py` fails any test that touches
the real log.
