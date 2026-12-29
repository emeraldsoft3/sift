# LLM-judged gate result (2026-12-26)

The 50-finding label sheet was judged by an independent LLM, not by a
human. This is recorded honestly as an **LLM-judged gate**, not a human
gate: two LLMs can share wrong assumptions, so this unblocks direction
but does not replace human spot-checking of disagreements.

Judge counts: artifact 1, promising 36, unsure 13 (all sdtrig_pmp logs
truncated to 2000-byte tails, excluded from scoring).

Scorer (`scripts/score_labels.py`) result:

- Overall agreement: 33/37 = 89.2% (gate >= 90%) — FAIL, narrowly
- Artifact agreement: 1/1 = 100% (gate >= 90%) — pass, tiny sample
- Critical errors (judged promising, classifier artifact-likely): 4
  (gate = 0) — FAIL

All 4 critical disagreements (ids 6, 25, 28, 34) share one cause: the
classifier's uninitialized-memory rule fires on a5/5a fill bytes on the
mismatch line, but the judge found those bytes are the shared
pre-initialized buffer contents returned stale after a valid preceding
cross-boundary store — i.e. a promising store-to-load forwarding
mismatch, not a harness artifact. Fix direction: do not treat fill
bytes as artifact evidence when the commit trace shows a preceding
store to the same buffer whose bytes the load missed.

Gate verdict: NOT passed. Next: fix the fill-byte rule, re-score for
direction, then confirm on a fresh label set before claiming the gate.


## Fill-byte fix and re-score (2026-12-26)

Fix in `src/sift/classify.py`: the uninitialized-memory rule no longer
fires when the commit trace shows a store committing before the marked
(`<--`) mismatch access with the same base register rs1 — a preceding
store to the same buffer. Fill bytes are then pre-initialized buffer
contents returned stale, not harness evidence. Without a commit trace
(truncated log) the rule still fires, so the one judged-artifact row
(id 40) stays artifact-likely. Three regression tests cover
same-buffer store (promising), other-buffer store (artifact), and no
commit trace (artifact); classify tests 11/11, scorer tests 6/6.

Re-classifying the same 50 logs flipped exactly ids 6, 25, 28, 34 from
artifact-likely to promising and nothing else. Re-score against the
same LLM labels:

- Overall agreement: 37/37 = 100% (gate >= 90%)
- Artifact agreement: 1/1 = 100% (gate >= 90%) — still a sample of one
- Critical errors: 0 (gate = 0)
- GATE: PASS on this label set

Honest caveat: this is not yet a passed gate. The rule was tuned on
these exact labels, so 100% here is expected by construction
(overfitting to the judge set). The artifact class has one sample and
13 unsure rows were excluded. Confirmation needs a fresh, unseen label
set — ideally with more artifact examples and full-length sdtrig_pmp
logs — judged before the classifier output is seen. Until then the
verdict is: direction fixed, gate unconfirmed.

## Confirmation set: two judges disagree (2026-12-29)

A fresh 60-finding confirmation bundle (30 artifact-likely / 30
promising by the classifier frozen at `e1233d7`, shuffled, verdicts
hashed before judging) was judged blind by two LLMs. They disagreed
fundamentally, so the gate is **undecidable from LLM judging alone** —
neither passed nor failed:

- Gemini Hydrogen Medium: artifact 36, promising 21, unsure 3.
  Vs frozen classifier: overall 51/57 = 89.5%, artifact agreement
  30/36 = 83.3% (below the >= 90% gate), critical errors 0.
- Gemini Neon: artifact 1, promising 59, unsure 0. Neon disassembled
  commit traces instead of pattern-matching fill bytes. Vs frozen
  classifier: overall 31/60 = 51.7%, critical errors 29 if Neon is
  right.
- Judge-vs-judge agreement: 22/57 = 38.6%.

Spot-checks supported Neon's direction on several rows (stored value
seen by an earlier load then lost; repeat load returning a different
value), though at least one per-row note was misread, so Neon is not
ground truth either. Hydrogen's agreement is correlated with the
classifier because both pattern-match a5/5a fill on the mismatch line.

Root cause found in the classifier, independent of either judge: the
2026-12-26 fill suppression compared preceding stores against the rs1
of the trace line marked `<--`, but that line is usually a later
handler instruction, not the mismatching load, so suppression rarely
fired.

## Trace-overlap fix (2026-12-29)

`src/sift/classify.py` now decodes the commit trace: the mismatching
load is identified by destination register + wrong value from the diff
line, and a preceding store with the same base register and an
overlapping offset range (no intervening write to the base register)
yields `promising:store-load-overlap`; fill bytes then never count as
artifact evidence. Difftest's CBO.INVAL GoldenMem sync desync is a
separate `artifact:cbo-inval-goldenmem-sync` rule taking precedence.
Classify tests 15/15, scorer tests 6/6.

Re-classifying the same 60 confirmation logs (direction only):
59 promising / 1 artifact-likely (id 28, the CBO.INVAL row); exactly
the 29 frozen-artifact rows Neon called promising flipped. That is
100% agreement with Neon and 38.6% with Hydrogen **by construction** —
the fix was designed from this set, so this is overfitting evidence,
not a gate pass. The original 50 logs are unchanged in aggregate
(49 promising / 1 artifact-likely).

Next: freeze this classifier, build a fresh unseen confirmation set
with more genuine artifact examples, and judge it blind — ideally
with deterministic trace-overlap adjudication and human/community
spot-checks of disagreements — before claiming any gate.
