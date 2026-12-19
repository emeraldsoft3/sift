# Day 3 — log-only classifier fix + hand-label sheet (2026-12-19)

## The flaw
Day 2: classifying `.S`+log together called 90/90 findings
artifact-likely, because every `.S` contains harness data fill
`.8byte 0xa5a5a5a55a5a5a5a`. The fill in the *source* proves nothing —
it only matters if the a5 pattern shows up as a *differing value* in
the log (the core actually read uninitialized memory).

## The fix (`src/sift/classify.py`)
1. Classify the log only; `.S` source text is accepted for API
   compatibility but never scanned.
2. In the log, a5/5a counts as artifact evidence only on a
   mismatch/diff line, not anywhere it merely appears.
3. Rest unchanged: conservative, `unknown` never auto-dismissed,
   in-log artifact still wins over promising.

Tests: 8/8 pass (`python3 tests/test_classify.py`), including the
exact Day 2 flaw case now classifying promising.

## Re-classification of the 90-pair Day 2 sample (log-only, fixed)
- artifact-likely: 16/90 (17.8%) — Day 2 log-only said 52/90 (57.8%)
- promising: 74/90 (82.2%) — Day 2 said 38/90 (42.2%)
- unknown: 0

By source (artifact/promising): main 4/36, neura_f1 4/11,
neura_f2 5/10, neura_f3 2/8, neura_f4 1/9.

Caution: the swing shows how much of Day 2's "artifact" was a5
appearing off mismatch lines. 82% promising is likely over-promising;
the hand labels decide.

## Hand-label sheet
`scripts/make_label_sheet.py` picked a stratified 50 of the 90
(proportional per source, evenly spaced, deterministic):
- `corpus/labels.csv` — blank `human_label`
  (artifact / promising / unsure), no classifier verdict shown
- `corpus/verdicts_hidden.csv` — verdicts, for scoring afterwards
  against the >=90% artifact-agreement gate

Both stay local (corpus/ is git-ignored).
