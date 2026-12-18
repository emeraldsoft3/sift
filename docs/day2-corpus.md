# Sift Day 2 — corpus inventory and first classifier run (2026-12-18)

## ES-4060 findings inventory (read-only, fuzzers untouched, load 6.00 before/after)

`~/xs-dev/bug_hunt/` total 219 MB. Paired `.S`+`.log` findings:

| Source | .S | .log | pairs | size |
|---|---|---|---|---|
| main `findings/` | 1501 | 597 | 597 | 18 MB |
| `neura_f1/findings/` | 122 | 122 | 122 | 3.0 MB |
| `neura_f2/findings/` | 132 | 132 | 132 | 3.2 MB |
| `neura_f3/findings/` | 25 | 16 | 16 | 180 KB |
| `neura_f4/findings/` | 20 | 11 | 11 | 140 KB |

Note: main has 904 unpaired `.S` (no matching `.log`).

## Sample relayed to Mac

90 pairs (180 files, 1.48 MB), evenly spaced across each source
(main 40, neura_f1 15, neura_f2 15, neura_f3 10, neura_f4 10),
stored under `corpus/<source>/`. `corpus/` is git-ignored
(verified with `git check-ignore`); no findings are committed or pushed.

## Classifier run (`src/sift/classify.py`, python3 stdlib)

Log-only classification (the meaningful mode, see flaw below):

- artifact-likely: 52/90 (57.8%)
- promising: 38/90 (42.2%)
- unknown: 0/90 (0.0%)
- By source — main: 24 artifact / 16 promising; neura_f1: 12/3;
  neura_f2: 13/2; neura_f3: 2/8; neura_f4: 1/9.
- Rules fired: `promising:abort` 90, `artifact:uninitialized-memory` 52,
  `nondeterminism:wfi-timer` 6.

## Flaw found

Classifying `.S`+`.log` combined gives 90/90 artifact-likely: every
sampled `.S` contains the harness data-section fill
`.8byte 0xa5a5a5a55a5a5a5a`, so the uninitialized-memory rule fires on
the test source itself, not on the mismatch. Fix queued for Day 3:
classify the log (and specifically the mismatch line), not the `.S`
data section; only treat `a5a5a5a5` as artifact evidence when it
appears in the reported differing value.

## Next

Hand-label 50 sampled findings, measure classifier agreement
(Week 1 gate: >=90% on the artifact class).
