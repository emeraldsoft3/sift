# Sift — Difftest Finding Minimizer & Triager

**Name:** Sift (tagline: *sift the findings, keep the bugs*). Alternatives considered: Difftriage, Minima, Shard. "Sift" is short, memorable, and describes exactly what it does to 1,287 fuzzer findings.

## Problem
Differential fuzzers (XiangShan emu vs NEMU, Zaqal vs Spike/NEMU) produce findings faster than a human can validate them. Most findings are not reportable bugs: harness artifacts (uninitialized-memory fill `a5a5a5a5`, self-modifying code without `fence.i`, WFI/timer-interrupt nondeterminism, MMIO differences), duplicates of known issues, or timeouts. Reporting an unvalidated finding costs maintainer trust; XiangShan history shows duplicates/disputed bugs are the top rejection cause.

## What Sift does
Input: a failing test (`.S` / ELF) + difftest log.
Output:
1. **Minimized reproducer** — smallest instruction sequence that still triggers the same mismatch signature.
2. **Classification** — likely RTL bug / harness artifact / nondeterminism / timeout / known-pattern, with the rule that fired.
3. **Clean-upstream reproduction** — pass/fail on current upstream HEAD, not a stale local branch.
4. **Duplicate check** — search terms + candidate existing issues/PRs.
5. **Ready-to-file issue** — XiangShan bug-report template filled in (branch, commit, environment, workload, expected vs actual, first diverging PC/register).

## Architecture
- **Oracle interface:** pluggable runner (XiangShan emu, Zaqal sim, Spike/NEMU-only pre-filter). Each oracle call returns a *signature*: first diverging PC, register/CSR, expected vs actual, exception type. Reduction preserves the signature, not just "any failure".
- **Reducer:** block-level ddmin first (remove chunks of instructions), then instruction-level, then operand simplification (replace immediates/registers with simpler values). Assembly-aware: never break labels, trap handlers, or alignment the test depends on; keep a validity check (assembles + reaches the diverging PC).
- **Classifier rules (learned from real rejections):** SMC without `fence.i`; `a5a5a5a5`/partial-byte uninitialized patterns; WFI + timer interrupt timeout; MMIO load/store mismatch; CSR nondeterminism (time/cycle); vector-unit deprioritized areas; pointer-masking/NAPOT "not a bug" patterns. Conservative: unknown stays "unknown", never auto-dismissed.
- **Caching/parallelism:** hash test+signature, cache oracle results, run interestingness checks in parallel across ES-4060 cores (respecting fuzzer load) and the Mac.
- **Report generator:** markdown issue body + minimal `.S` + reproduction commands.

## Phases
1. **Week 1 — Ingest & classify.** Parse existing `bug_hunt/findings/` (1,287 files): extract category, signature, patterns. Ship classifier v1; measure: how many findings are artifacts vs unknown vs promising. *Test:* hand-label 50 findings, classifier agreement ≥90% on artifact class.
2. **Week 2 — Reducer.** ddmin over assembly blocks with signature-preserving oracle against XiangShan emu (minimum config). *Test:* take 5 known findings, reduce each to ≤20 instructions or report why not; runtime budget per finding measured.
3. **Week 3 — Clean-upstream gate + duplicate check.** Reproduce minimized case on fresh upstream worktree; GitHub search for signature terms/module. *Test:* one finding goes end-to-end to a draft issue a maintainer could act on.
4. **Week 4 — Polish & release.** CLI (`sift triage <dir>`, `sift reduce <file>`, `sift report <case>`), README with the 1,287-findings case study, Zaqal adapter stub. *Test:* full pipeline run over the findings corpus; summary report generated.

## Success criteria
- Findings corpus triaged in hours, not weeks.
- Every reported bug: minimized, reproduced on clean upstream, duplicate-checked.
- Zero "not a real bug" / duplicate closures caused by unvalidated reports after adoption.
- Public repo other RISC-V teams can adopt (XiangShan adapter first, generic oracle interface).

## Risks & mitigations
- Oracle too slow → signature caching, block-first reduction, Spike/NEMU pre-filter, parallelism.
- Overfit classifier → conservative unknown class, rules documented with the rejection that taught each one.
- Maintainers still dispute → clean-upstream evidence + minimal repro is the strongest possible position.
