# Sift Roadmap

*Sift the findings, keep the bugs.*

Sift turns raw differential-fuzzing findings (a failing `.S`/ELF plus a
difftest log) into maintainer-ready bug reports: classified, minimized,
reproduced on clean upstream, and duplicate-checked. It is built in the
open for the RISC-V community under the Apache-2.0 license.

Design background lives in [PLAN.md](PLAN.md). This document is the
execution plan: four one-week phases, day by day, each with exit criteria
that must pass before the next phase starts.

**Status:** Week 1, Day 1 in progress (started 2026-12-18).
**Corpus:** ~2,000 findings on the ES-4060 fuzzing machine
(`~/xs-dev/bug_hunt/`, main + isolated instances). Findings are never
committed to this repo (`.gitignore` excludes `findings/` and `*.log`);
only hand-labeled metadata and small synthetic examples are.

## Phase 1 — Week 1: Ingest & classify

Goal: every finding in the corpus gets a verdict
(`promising` / `artifact-likely` / `nondeterminism/timeout` / `unknown`)
with the rule that fired, and we can prove the classifier is trustworthy.

| Day | Work | Output |
|-----|------|--------|
| 1 | Inventory the existing classifier (`src/sift/classify.py`); run existing tests; define the corpus-transfer plan (what to copy from ES-4060, sizes, naming) without copying yet | Test result recorded; corpus plan below |
| 2 | Corpus ingest: copy a bounded sample (logs + `.S`, capped size) to the Mac; write `ingest.py` to walk a findings directory and emit one JSON record per finding (file, category, signature fields) | `sift ingest` prototype + sample JSONL |
| 3 | Signature extraction: first diverging PC, register/CSR, expected vs actual, exception type, timeout/abort markers; deduplicate identical signatures | Signature schema in `docs/SIGNATURE.md`; dedup counts |
| 4 | Classifier v1 rules from real rejections (uninitialized `a5a5a5a5`, SMC without `fence.i`, WFI/timer nondeterminism, MMIO, CSR time/cycle); hand-label 50 findings | `examples/labels.csv` (50 rows, no raw logs) |
| 5 | Measure classifier vs hand labels; tune rules; write Week 1 report (artifact vs unknown vs promising counts) | `docs/week1-report.md` |

**Exit criteria**
- [ ] Classifier agreement ≥ 90% with the 50 hand-labeled findings on the
      artifact class; no hand-labeled promising finding classified as artifact.
- [ ] Full sample corpus ingested and classified end-to-end in one command.
- [ ] Unknown stays unknown — conservative by design, never auto-dismissed.

### Corpus plan (Day 1 decision, copy on Day 2)
- Source: ES-4060 `~/xs-dev/bug_hunt/` findings (main + `neura_f1`–`f4`
  isolated instances). Do not disturb the running fuzzers; copy read-only,
  capped (`rsync --max-size`, sample per category first).
- Destination: Mac `~/Desktop/Projects/Sift/corpus/` (git-ignored), or a
  sibling directory if size demands it. Check total size before copying.
- Keep `.S` + matching log pairs together; preserve instance/category in
  the path so provenance survives ingest.
- Nothing from the corpus is pushed to GitHub; only counts, signatures,
  and labels are.

## Phase 2 — Week 2: Reducer

Goal: shrink a promising finding to the smallest instruction sequence that
still triggers the *same mismatch signature*.

| Day | Work | Output |
|-----|------|--------|
| 1 | Oracle interface: pluggable runner returning a signature (XiangShan emu first, Spike/NEMU pre-filter, Zaqal adapter stub) | `src/sift/oracle.py` + interface doc |
| 2 | Block-level ddmin over assembly chunks; validity check (assembles, reaches diverging PC); never break labels/trap handlers/alignment | `src/sift/reduce.py` block pass |
| 3 | Instruction-level ddmin + operand simplification (immediates/registers) | Reducer v1 complete |
| 4 | Signature caching (hash test+signature), parallel interestingness checks with load caps | Cache + `--jobs` |
| 5 | Run on 5 known findings; measure size and runtime per finding | `docs/week2-report.md` |

**Exit criteria**
- [ ] 5 known findings each reduced to ≤ 20 instructions, or a written
      reason why not.
- [ ] Reduced case preserves the original signature (same diverging
      PC/register class), verified by re-running the oracle.
- [ ] Runtime budget per finding measured and documented.

## Phase 3 — Week 3: Clean-upstream gate + duplicate check

Goal: a minimized case is only reportable once it reproduces on current
upstream HEAD and is not already known.

| Day | Work | Output |
|-----|------|--------|
| 1 | Clean-upstream reproduction: fresh worktree at upstream HEAD, build/run minimized case, record commit + result | `src/sift/reproduce.py` |
| 2 | WARL/spec-ambiguity guardrails: flag findings in known not-a-bug territory (WARL fields, pointer masking, SMC) for human review | Guardrail rules + tests |
| 3 | Duplicate check: extract search terms (module, CSR, signature) and query GitHub issues/PRs | `src/sift/duplicates.py` |
| 4 | Report generator: maintainer-ready issue body (branch, commit, environment, workload, expected vs actual, first diverging PC/register) + minimal `.S` + repro commands | `src/sift/report.py` |
| 5 | End-to-end dry run: one finding from corpus to draft issue | Draft issue a maintainer could act on |

**Exit criteria**
- [ ] One finding goes end-to-end: classify → reduce → reproduce on clean
      upstream → duplicate check → draft issue.
- [ ] No report is generated for a case that fails clean-upstream
      reproduction; it is labeled stale/artifact instead.

## Phase 4 — Week 4: CLI, polish & release

Goal: someone else can install Sift and triage their own findings.

| Day | Work | Output |
|-----|------|--------|
| 1 | CLI: `sift triage <dir>`, `sift reduce <file>`, `sift report <case>` with `--help` and sane defaults | `src/sift/cli.py`, console entry point |
| 2 | Packaging: `pyproject.toml`, version, install-from-clone verified on a clean checkout | v0.1.0 tag candidate |
| 3 | Docs: README case study (corpus counts), adapter guide for other cores (Zaqal stub), contributing guide | `docs/ADAPTERS.md`, `CONTRIBUTING.md` |
| 4 | Full pipeline run over the corpus; summary report; fix what breaks | `docs/week4-report.md` |
| 5 | Release v0.1.0 on GitHub; announce to the RISC-V community | Tagged release + notes |

**Exit criteria**
- [ ] Full pipeline over the findings corpus produces a summary report.
- [ ] Clean-clone quickstart in the README works verbatim.
- [ ] v0.1.0 tagged; Apache-2.0 license and contribution path in place.

## Beyond v0.1 (unscheduled)

- More oracle adapters (other RISC-V cores, Spike-only pre-filtering).
- Operand-level and CFG-aware reduction.
- Learned classifier on top of the rule base, trained on hand labels —
  rules stay as the conservative floor.
- CI integration: nightly triage of new fuzzer findings.

## Principles

- **Conservative classification.** Unknown is never auto-dismissed; a
  missed bug costs more than a human glance.
- **Signature-preserving reduction.** "Still fails" is not enough; it
  must fail the same way.
- **Evidence before reporting.** Minimized + clean-upstream reproduced +
  duplicate-checked, or it does not get filed. Maintainer trust is the
  product.
- **Rules carry their history.** Every classifier rule documents the real
  rejection or artifact that taught it.
