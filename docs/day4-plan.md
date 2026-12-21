# Day 4 plan — score the hand labels, fix disagreements, then ingest + signatures

Status when written (2026-12-21): Day 3 done (`b03dca8`), label sheet
ready and verified — `corpus/labels.csv`, 50 rows (main 22, neura_f1 8,
neura_f2 8, neura_f3 6, neura_f4 6), all `human_label` blank, every
referenced log and paired `.S` present and non-empty. Verdicts stay
hidden in `corpus/verdicts_hidden.csv` (both git-ignored). Push of the
two local commits is held until the labels pass the gate.

Note on numbering: the roadmap's Week 1 put ingest on Day 2 and
signatures on Day 3; in practice Day 2 became corpus inventory and
Day 3 the log-only classifier fix + label sheet. This plan folds the
deferred ingest/signature work in after scoring, so no roadmap item is
dropped — it just lands later in Week 1.

## Step 0 — Ibrahim labels (the only blocker)

Fill `human_label` for all 50 rows: `artifact` / `promising` /
`unsure`, with a short `notes` reason where the call was close. Judge
from the log (and `.S` if needed) without looking at
`verdicts_hidden.csv` — the sheet deliberately carries no verdict.

## Step 1 — Score (one command)

```sh
python3 scripts/score_labels.py            # exit 0 pass / 1 fail / 2 incomplete
python3 scripts/score_labels.py --json     # machine-readable, for the report
```

`scripts/score_labels.py` (prepared 2026-12-21, tested on synthetic
data only) refuses to score a half-labeled sheet, excludes `unsure`
from denominators, and reports overall agreement, artifact-class
agreement, the confusion table, per-source agreement, and every
disagreement with the rule that fired. Gate = roadmap exit criteria:
overall ≥ 90%, artifact-class ≥ 90%, and zero human-promising rows
classified artifact-likely.

## Step 2 — Fix disagreements, by class, one rule at a time

Work the disagreement list in this order; each fix lands with a
regression test in `tests/test_classify.py` named for the failure:

1. **Critical: human promising → classifier artifact.** A dismissed
   real bug. Find which artifact rule fired (a5-on-mismatch-line is
   the prime suspect after Day 3) and narrow it until it cannot fire
   on that shape — or demote it to `unknown` when it co-occurs with a
   genuine register/CSR/PC mismatch. Never fix by special-casing a
   filename.
2. **Human artifact → classifier promising.** The over-promising Day 3
   predicted (82.2% promising). Look for a shared artifact signature
   the rules miss (new harness pattern, SMC without `fence.i`, MMIO,
   CSR time/cycle, WFI/timer) and add one rule per signature, with
   the real rejection that taught it in the rule comment.
3. **Human artifact/promising → unknown or nondeterminism/timeout.**
   Usually a missing promising/artifact pattern or an over-broad
   timeout/WFI match (filename matches count today — check whether
   the name, not the log, fired the rule).

Guard against overfitting the 50: tuning on the same rows that score
the gate inflates agreement. So after fixes, re-score for direction,
then confirm on fresh labels — a second stratified 50 from the
remaining sample (or the next corpus pull) labeled before its
verdicts are seen. The gate counts as passed on the confirmation set,
not on the tuning set. If disagreements are few (≤ 5) and none
critical, one confirmation batch is enough; if a whole class was
missed, label 50 more before claiming Week 1 exit.

Also record the `unsure` rate: a high rate means the artifact/
promising definitions need sharpening in the labeling guide before
anyone else can label for Sift.

## Step 3 — Ingest (deferred roadmap Day 2)

`src/sift/ingest.py`: walk a findings directory, emit one JSON record
per finding (JSONL): path, source/instance, category from filename,
paired `.S` presence, log size, classifier verdict + rules. Bounded
and read-only; corpus stays git-ignored, only counts are committed.
Run it over the 90-pair Mac sample first, then plan the full-corpus
run against ES-4060 counts from Day 2 (878 pairs) without disturbing
the fuzzers.

## Step 4 — Signatures + dedup (deferred roadmap Day 3)

Extract per finding: first diverging PC, register/CSR, expected vs
actual, exception type, timeout/abort markers. Write the schema to
`docs/SIGNATURE.md`, hash the signature, and report dedup counts on
the sample (how many of the 90 collapse into how many distinct
signatures, split by verdict). This is what makes the promising pile
triageable — and what the Phase 2 reducer must preserve.

## Exit criteria for Day 4

- [ ] 50/50 labeled, scored, gate verdict recorded in a Day 4 note
      (agreement numbers, disagreement classes, fixes made).
- [ ] Every disagreement either fixed with a regression test or
      written up as a known limitation with a reason.
- [ ] Confirmation labeling batch prepared if any rule changed.
- [ ] `ingest.py` + sample JSONL; `docs/SIGNATURE.md` + dedup counts.
- [ ] Push decision: held commits (Day 2 + Day 3 + Day 4) go up only
      on Ibrahim's word once the gate passes on confirmation labels.
