"""Analysis workbench: schema-checked loaders and aggregations for the local analysis app.

The app (`app/analyse_app.py`, `make analyse`) is a local exploration tool. It shows registry,
market and label-store facts and Sentinel feature series, always computed from the files under
`data/` at run time; it invents no number. Nothing here is an evaluation: fold 0 stays locked,
no model is fitted and no threshold is chosen. Registry dates are shown descriptively only and
never feed any model (circularity guard, CLAUDE.md).
"""
