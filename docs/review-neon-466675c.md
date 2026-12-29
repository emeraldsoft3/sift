# Whole-Project Review of Sift at Commit `466675c`

- **Reviewed commit:** `466675c` (`fix(classify): trace-overlap store-load detection, CBO.INVAL artifact rule`)
- **Date:** 2026-12-29
- **Reviewer:** Gemini Neon (independent review)
- **Files read:** `README.md`, `docs/PLAN.md`, `docs/ROADMAP.md`, `docs/llm-judged-gate.md`, `docs/day2-corpus.md`, `docs/day3-log-only-classifier.md`, `docs/day4-plan.md`, `src/sift/classify.py`, `src/sift/__init__.py`, `scripts/score_labels.py`, `scripts/make_label_sheet.py`, `tests/test_classify.py`, `tests/test_score_labels.py`, `.gitignore`

---

## A. Confirmed from the code/docs

All items below were verified directly from commit `466675c`.

### Repository state & tests
- Only step 1 (classifier prototype, label-sheet generator, scorer, and unit tests) exists in the repo: `src/sift/classify.py`, `src/sift/__init__.py` (empty), `scripts/make_label_sheet.py`, `scripts/score_labels.py`, `tests/test_classify.py`, `tests/test_score_labels.py`. No `pyproject.toml`, CLI package, `ingest.py`, `oracle.py`, `reduce.py`, `reproduce.py`, `duplicates.py`, or `report.py` exists yet; `examples/` contains only `.gitkeep`.
- Both test suites pass at `466675c`: `tests/test_classify.py` (15/15) and `tests/test_score_labels.py` (6/6).

### Concrete bugs and gaps in `src/sift/classify.py`
1. **Verdict precedence bug — `promising` overrides `nondeterminism` and `timeout`** (`src/sift/classify.py:160-168`):
   - `if "promising" in kinds and "artifact" not in kinds: verdict = "promising"` runs *before* `elif "timeout" in kinds or "nondeterminism" in kinds:`.
   - Because `promising:abort` (`src/sift/classify.py:48`, `r"ABORT at pc"`) fires on every XiangShan Difftest abort, any log with both `nondeterminism:wfi-timer` (or `timeout`) and `ABORT at pc` is classified `promising`, never `nondeterminism/timeout`. This is already visible in `docs/day2-corpus.md` ("Classifier run"): `nondeterminism:wfi-timer` fired 6 times, `promising:abort` fired 90/90, and `nondeterminism/timeout` verdicts were 0.
2. **Filename matching leaks test-template names into verdicts** (`src/sift/classify.py:157-159`, `42-43`):
   - `re.search(pat, name, re.I)` matches `RULES` against the filename. A log named `*_timer_interrupt_*.log` fires `nondeterminism:wfi-timer` even when the log shows `mip: 0x0` and a synchronous exception mismatch.
3. **`artifact:smc-no-fencei` fires on `fence.i` itself** (`src/sift/classify.py:42`):
   - Pattern `r"self.?modifying|fence\.i"` classifies a finding as `artifact-likely` whenever `fence.i` appears in the log or filename — including valid SMC *with* `fence.i` or a test exercising `fence.i`.
4. **`MISMATCH_LINE` is both fragile and over-broad** (`src/sift/classify.py:34-35`, `139-144`):
   - `r"mismatch|diff|expected|gold|actual|\bdut\b|\bref\b|abort"` matches XiangShan's `X different at pc = ...` line only accidentally via substring `"diff"` in `"different"`.
   - It also matches non-mismatch lines containing `"Difftest"`, `"REF Regs"`, or `"Gold:"` / `"DUT"`, and `a5_in_differing_value` does not check whether `a5a5a5a5`/`5a5a5a5a` is in the *differing* bytes vs matching bytes, nor does it match 16-bit fill (`a5a5`/`5a5a` from `lh`/`lhu`).
5. **`store_load_overlap` blind spots** (`src/sift/classify.py:72-136`):
   - **No RVC / AMO / FP / RVV decoding** (`src/sift/classify.py:72-82`): `_decode_access` only decodes 32-bit scalar `0x03` (load) and `0x23` (store). Compressed `c.lw`/`c.ld`/`c.sw`/`c.sd`, AMOs/SC (`0x2f`), FP (`0x07`/`0x27`), and vector loads/stores return `None`.
   - **Syntactic register-only aliasing** (`src/sift/classify.py:130`): requires `store[1] == base` (same register number `rs1`). When two different registers hold the same/adjacent address (e.g., `sd ..., -1(a1)` followed by `lhu ..., 6(t1)` with `a1 == t1`), it returns `False`.
   - **Forward scan over `entries` instead of last-writer** (`src/sift/classify.py:115-135`): scans `enumerate(entries)` from oldest to newest. Any *earlier* load into `reg` whose `data == wrong` and overlapped an earlier store returns `True`, even if a later load or ALU instruction actually wrote the diverging value.
   - **32-entry trace horizon**: relies solely on `COMMIT` lines present in the log (`src/sift/classify.py:85-95`); any store outside the commit-trace ring buffer is invisible and falls back to `artifact:uninitialized-memory`.
   - **XiangShan-specific regexes**: `COMMIT` (`line 51`), `DIFF` (`line 54`), and `CBO_INVAL_SYNC` (`line 36`) are coupled to XiangShan `emu` + NEMU stdout strings.

### Concrete gaps in scoring, sampling, and tests
6. **`scripts/score_labels.py` penalizes `unknown` and lacks minimum-sample guards**:
   - `HUMAN_LABELS = {"artifact", "promising", "unsure"}` (`scripts/score_labels.py:42`) has no `nondeterminism/timeout` or `unknown` mapping, and lines `19-20` + `117` explicitly score any classifier verdict of `unknown` or `nondeterminism/timeout` as a disagreement. This contradicts the conservative principle stated in `README.md` (lines 16-17) and `docs/ROADMAP.md` ("Principles").
   - `unsure` rows are excluded from all denominators with no cap (`scripts/score_labels.py:113-115`), and `artifact_rate` is skipped if `human_artifact == 0` (`line 141`). As documented in `docs/llm-judged-gate.md` (lines 14, 43-44), a 1-row artifact class passed the artifact-agreement check at `1/1 = 100%`.
7. **`scripts/make_label_sheet.py` stratifies only by source directory and can clip the last source**:
   - `scripts/make_label_sheet.py:31-34` uses `k = max(1, round(n * len(logs) / total))` followed by `picked[:n]`, which truncates the last source alphabetically if rounded counts exceed `n`, and does not stratify by failure signature or artifact class.
8. **Test gaps** (`tests/test_classify.py`, `tests/test_score_labels.py`):
   - Both test files mutate `sys.path` (`test_classify.py:2`, `test_score_labels.py:9-13`) because there is no `pyproject.toml`.
   - `tests/test_classify.py` has no tests for: `nondeterminism:wfi-timer` + `ABORT at pc`, `artifact:smc-no-fencei`, filename-triggered rules, negative 12-bit offsets, multiple loads to the same destination register, `mcause`/CSR diff lines (`mcause different at pc = ...`), or RVC/AMO instructions.
   - `tests/test_score_labels.py` has no tests for: duplicate IDs, extra verdict rows, missing CSV columns, all-`unsure` (`scored == 0`), `human_artifact == 0`, `HUMAN_ALIASES` (`artifact-likely`), or `--json` CLI mode.

---

## B. Design judgement

### 1. Architecture
- **The 5-stage pipeline is slightly misordered and missing a stage.** In `docs/PLAN.md` ("What Sift does") and `README.md`, deduplication is stage 4 (against GitHub issues), while local signature extraction + local deduplication is only mentioned as a Day 3 subtask (`docs/ROADMAP.md` Phase 1 Day 3, `docs/day4-plan.md` Step 4).
  - **Right order:** `Ingest & Signature Extract` -> `Local Dedup (cluster identical root causes)` -> `Classify (cheap log filter)` -> `Clean-Upstream Repro (fast check on raw/minimized)` -> `Reduce (only promising, unique, upstream-reproducing cases)` -> `External Duplicate Search` -> `Report`.
  - **Why reorder:** Running an expensive ddmin reducer (tens to hundreds of emulator runs) on 50 copies of the same cross-boundary LSQ bug, or on a bug that is already fixed on upstream `HEAD`, wastes 90%+ of compute. Checking **upstream HEAD on the unreduced test first** (1 emulator run) immediately kills stale-branch findings before spending 100 runs minimizing them; re-verify upstream HEAD once at the end on the minimized `.S`.
- **"Generic oracle interface, XiangShan adapter first" is fine *if* kept tiny (1 Protocol with 2 methods), premature if over-engineered.** A single `Oracle.run(asm_path) -> RunResult(signature, log_text, timed_out)` Protocol is ~20 lines and costs nothing. Do not build a plugin registry, Zaqal stub, or Spike pre-filter until XiangShan end-to-end works on 5 real bugs.

### 2. Classifier (`src/sift/classify.py`)
- **The core framing of `artifact` vs `promising` needs a sharper boundary.** A log-only classifier cannot prove "real RTL bug" — it can only separate **known harness/difftest failure modes** from **everything else**. Currently `classify.py` uses positive bug-pattern recognition (`promising:store-load-overlap`) to cancel out a broken negative rule (`artifact:uninitialized-memory`). That is backwards:
  - **`a5a5a5a5`/`5a5a5a5a` on a mismatch line is NOT a reliable artifact signal in a fuzzer that pre-fills scratchpad RAM with `0xa5a5a5a55a5a5a5a` in both DUT and REF.** When both DUT and REF share the same initial fill, reading `a5a5a5a5` on a mismatch means *one* of them wrote or didn't write that address — usually a real forwarding/coherence bug, not uninitialized memory. True uninitialized-memory artifacts occur when DUT and REF disagree on initial RAM contents, which is better detected by checking "no prior store to that address *and* mismatch is `0` vs `a5a5a5a5`" — or fixed in the fuzzer harness itself.
- **Keep rules, not a learned model, for v0.1 — but make them structured trace-semantics checks, not raw regexes.**
  - Parse the log into a structured `FindingLog` (diff lines `{reg, pc, right, wrong}`, `ref_regs`, `ref_csrs` including `mip`/`mie`/`mcause`/`mtval`/`pc`, `commit_trace`, `cbo_sync_events`, `pma_fails`, `timeout`).
  - Fix `store_load_overlap`:
    1. Scan **backwards** from the end of `entries` for the *last* commit writing `reg` (stop if an ALU/CSR instruction wrote `reg`, not a load).
    2. Compute **effective addresses** using `REF Regs` (`ref_regs[base] + offset`, invalidating if `base` was modified between the access and dump). This solves the `a1` vs `t1` aliasing blind spot (`crosspage_forward`).
    3. Decode RVC (`c.lw`/`c.ld`/`c.sw`/`c.sd`) and AMOs (`0x2f`) as memory accesses.
  - Fix `RULES`:
    - Never run log regexes against `name` (filename). Record filename category as metadata only.
    - Fix verdict precedence: `artifact` > `nondeterminism/timeout` > `promising` > `unknown`.
    - Replace `r"self.?modifying|fence\.i"` with an actual trace check: a store whose effective address falls inside the executed instruction PC range (`[min_pc, max_pc]`) with no intervening `fence.i` (`inst & 0x707f == 0x100f`).
    - Replace `nondeterminism:wfi-timer` string match with a CSR/trace check: `wfi` (`0x10500073`) in trace, or `mcause` with interrupt bit set (`bit 63 == 1`) / `mip != 0` differing between DUT and REF.
  - **How `unknown` should be used:** Emit `unknown` whenever a finding triggers an ambiguous heuristic (e.g., `a5a5a5a5` on a truncated log with no commit trace, or `mcause` 6 vs 7 on MMIO PMA where spec priority can be disputed). Right now `unknown` is 0/90 (`docs/day3-log-only-classifier.md:21`) — a conservative classifier that never outputs `unknown` is not actually conservative.

### 3. The gate / evaluation
- **The current gate (`>=90%` overall + `>=90%` artifact + `0` critical) has two structural flaws:**
  1. **Class-imbalance collapse:** If the corpus is 95% real forwarding bugs and 5% artifacts (as the confirmation set turned out to be), overall agreement is dominated by `promising`, while artifact agreement has `n = 1` and is statistically meaningless.
  2. **Scoring penalizes `unknown` (`scripts/score_labels.py:19-20`).** Scoring `unknown` as a miss against `>=90%` forces tuning that eliminates `unknown`, undermining the conservative principle.
- **Better gate definition:**
  - Require a **balanced evaluation set** with at least **20–30 genuine artifacts spanning >=4 distinct artifact classes** (timeout, CBO.INVAL sync, WFI/timer interrupt, SMC without `fence.i`, real uninitialized-RAM mismatch) AND **20–30 promising bugs spanning >=4 distinct bug classes** (LSQ forwarding, RVV, BPU/fetch, CSR/exception).
  - Track **three separate metrics**: (1) Critical error rate (`promising -> artifact`) = **0%**; (2) Artifact precision (`artifact-likely` actually artifact) **>=95%**; (3) Coverage (`1 - unknown_rate`) reported separately, not punished as an error.
- **Critique of the three labeling ideas:**
  - **LLM-judge gate:** Useful as a fast *disagreement finder* (the Hydrogen vs Neon split exposed a real bug in `classify.py`), **unsuitable as a pass/fail gate**.
  - **XiangShan contribution history (merged PR = bug, closed invalid = artifact, closed duplicate = duplicate):** **Strongest available dataset idea**, with three caveats:
    1. *Selection bias:* Already-filed issues are pre-filtered by humans, so obvious harness artifacts are underrepresented — supplement with synthetic/deliberately-broken harness runs (missing `fence.i`, timer jitter, forced timeout) for deterministic ground-truth artifacts with zero hand-labeling time.
    2. *Class separation:* Keep `duplicate` and `disputed/spec-ambiguity` (WARL, PMA priority) separate from `artifact`.
    3. *Leakage:* Split by PR/issue date or bug family; never tune rules on the same PRs you score.
  - **Community labeling:** Unrealistic before v0.1 has external users; publish a 1-page labeling guide later, don't block Week 1 on it.

### 4. Reducer
- **Three real traps in the planned ddmin approach (`docs/PLAN.md`, `docs/ROADMAP.md` Phase 2):**
  1. **Signature definition:** "First diverging PC" is *not* stable during reduction — deleting instructions shifts every subsequent PC. Use a **PC-independent signature**: `(mismatch_kind, reg_or_csr_class, fault_cause_or_none)` or `(diff_op_mnemonic, wrong_vs_right_pattern)`.
  2. **Assembly validity vs semantic preservation:** Deleting instructions in a fuzzer `.S` often breaks register setup (`a0`/`a1`/`t1`) or turns a forwarding bug into a random PMA fault. Partition `.S` into `(prologue/setup, body_blocks, trap_handler/epilogue)` and only reduce `body_blocks` first.
  3. **Oracle cost:** Naive instruction-level ddmin on a 500-instruction test can take hundreds of emulator runs.
- **Smallest useful version to build first:** A window/binary-search + block-ddmin reducer that keeps prologue + trap handler fixed, enforces a per-run timeout (`2x` original wall time) and a hard run budget (`--max-runs 40`), preserves a PC-independent signature, and writes the smallest `.S` found even if stopped early. Skip operand simplification until block+line ddmin works.

### 5. Clean-upstream reproduction
- Decouple reproduction from building `emu` on every run: accept `--upstream-emu <path>` and `--upstream-ref <path>` (or a cached worktree keyed by upstream `HEAD`), reject `dirty: 1` unless `--allow-dirty` is passed, and record upstream URL, exact commit SHA, `dirty` flag, build config name, `emu` + NEMU binary SHA256, NEMU commit SHA, command line, and pass/fail + signature.
- Run this **before** full reduction (1 run on the original failing `.S`) to kill stale-branch bugs immediately, then 1 confirmation run on the minimized `.S`.

### 6. Duplicate check
- Keep it simple and advisory-only in v0.1: query GitHub's public search (`gh search issues --repo OpenXiangShan/XiangShan` or REST API) using 2–3 targeted queries built from the structured signature (failing instruction/extension, CSR, subsystem keyword).
- Do not build embeddings/vector DBs in v0.1, and **never auto-suppress** a finding as duplicate — present the top 5 candidate issues/PRs in the draft report for human review.

### 7. CLI / UX / packaging
- Add `pyproject.toml` immediately (stdlib-only, `requires-python = ">=3.9"`, `[project.scripts] sift = "sift.cli:main"`).
- Command shape: `sift classify <log_or_dir> [--json]`, `sift ingest <dir> --out findings.jsonl` (classify + signature + local dedup in one command), `sift reduce <case.S> --oracle xiangshan ...`, `sift report <case_dir>`.
- Adoption drivers for other RISC-V teams: instant `pip install -e .`, clean JSON schema, a 30-line `Oracle` + `LogParser` adapter example, and a working reducer.

### 8. Tests
- Keep raw fuzzer corpora (`corpus/`, `findings/`, `*.log`), large binaries/ELFs, and unreleased vulnerability reproducers out of git.
- Commit small sanitized synthetic (or already-patched public-bug) minimal log fixtures in `tests/fixtures/`.
- Add: (1) precedence matrix tests for `classify()`, (2) trace-decoder edge-case tests (negative offsets, off-by-one boundaries, RVC, AMO, base-reg aliasing, multiple loads to same `dst`, `x0`), (3) property/fuzz tests on random instruction streams, and (4) a regression policy requiring both a positive and a negative/boundary test for every rule change.

### 9. Optional LLM plugin
- **Do NOT build an LLM plugin now (defer past v0.1).** The confirmation-set experiment (`docs/llm-judged-gate.md`) showed 61.4% judge-vs-judge disagreement and per-row trace misreads; adding it before deterministic trace parsing + reduction risks rubber-stamping and complicates privacy for unreleased RTL bugs.
- If added in v0.2+: opt-in `sift explain` / `--adjudicate`, provider-neutral (OpenAI-compatible / local Ollama), record `{model, prompt_hash, timestamp, raw_response}`, never allow auto-dismissal to `artifact`, and verify cited trace indices deterministically.

### 10. Community & adoption
- Ship a real before/after reduction example in `examples/` (e.g., 400 instructions -> 8 instructions on a patched public bug).
- Separate core (`sift.pipeline`, `sift.ddmin`, `sift.schema`) from XiangShan-specific parsing/oracle (`sift.adapters.xiangshan`).
- Publish a 1-page `docs/LABELING.md` with 5–6 worked examples once the rules stabilize.

### 11. Roadmap & priorities
- **Biggest risk:** Spending weeks perfecting a log-only classifier and debating LLM-judge gates while zero findings are locally deduplicated, minimized, or reproduced on upstream `HEAD`.
- **Next 3 things to build, in order:**
  1. Fix classifier bugs + add structured signature extraction & local dedup (`ingest.py`).
  2. Build minimal signature-preserving block-ddmin reducer (`oracle.py` + `reduce.py`) with clean-upstream pre-check.
  3. Package as installable CLI (`pyproject.toml` + `cli.py`) + 1 end-to-end report (`report.py`).
- **Explicitly do NOT build yet:** optional LLM plugin, Zaqal adapter, Spike pre-filter, operand-level simplification, embedding-based duplicate search, or another round of LLM-only gate judging.

---

## C. Speculative / unverified

1. **Prevalence of genuine artifacts across the full ~878-pair ES-4060 corpus:** The 60-finding confirmation set only contained 1 genuine artifact (`CBO.INVAL`), but the full corpus may contain timeouts, WFI/timer nondeterminism, MMIO mismatches, or SMC without `fence.i` that were not sampled. *Verify by:* running `ingest.py` + structured signature clustering across all 878 pairs on ES-4060.
2. **Oracle runtime during ddmin on XiangShan `emu`:** Confirmation logs showed host times from ~7s to ~157s per run (outside the git repo), which would make a 100-run ddmin take 12 minutes to 4 hours per finding unless a minimum-config `emu` or fast-fail cycle cap is used. *Verify by:* benchmarking 5 real findings through a prototype reducer on the target machine.
3. **Maintainer preferences and historical rejection breakdown in XiangShan:** Whether maintainers prefer `sift`-formatted issues or how often they reject misaligned-MMIO `mcause` 6-vs-7 or `sdtrig` findings cannot be verified from this repo. *Verify by:* auditing the maintainer's XiangShan issue/PR history.
4. **Commit-trace richness on other RISC-V cores (BOOM, CVA6, Rocket, Zaqal):** Other simulators often emit only the failing PC/register without a 32-instruction commit ring buffer. *Verify by:* inspecting actual difftest logs from at least one non-XiangShan core before freezing the generic `LogParser` interface.
5. **Representativeness of synthetic injected artifacts:** Synthetic artifacts guarantee ground truth without human labeling, but may miss unusual real-world harness faults. *Verify by:* combining synthetic artifacts with human-verified historical rejections.

---

## D. Prioritised action list

1. **Fix confirmed bugs in `src/sift/classify.py` and add regression tests** — *0.5 day.*
   - Fix verdict precedence (`artifact` > `nondeterminism/timeout` > `promising` > `unknown`), stop running log regexes on `name`, fix `artifact:smc-no-fencei`, fix `store_load_overlap` (reverse scan, effective-address overlap via `REF Regs`, RVC + AMO decoding), and emit `unknown` on truncated fill-byte logs.
   - *Unblocks:* Trustworthy triage without silent `nondeterminism`/`timeout` suppression or aliasing false negatives.
2. **Build structured signature extraction + local deduplication (`src/sift/ingest.py`)** — *1 day.*
   - Cluster the 878-pair corpus by PC-independent signature to reveal how many distinct bugs exist.
   - *Unblocks:* Workload sizing, reducer preservation target, and eliminating duplicate work.
3. **Add `pyproject.toml` and minimal `sift` CLI (`classify`, `ingest`)** — *0.5 day.*
   - Remove `sys.path.insert` hacks from `tests/` and `scripts/`.
   - *Unblocks:* Clean installation, external testing, and scriptable pipeline stages.
4. **Build `oracle.py` (XiangShan adapter) + upstream-HEAD pre-check + block-ddmin `reduce.py`** — *2–3 days.*
   - 1-run upstream check on raw `.S` first; then block-level ddmin preserving PC-independent signature with `--max-runs` and per-run timeout; benchmark on 5 distinct clusters.
   - *Unblocks:* The core value of Sift (shrinking 500-instruction crashes to <=20 instructions).
5. **Replace the LLM-only gate with a hybrid ground-truth benchmark** — *1 day.*
   - Combine deterministic synthetic/injected artifacts + maintainer's XiangShan PR/issue history (separate `duplicate` class), and update `scripts/score_labels.py` to report `unknown` as coverage with minimum class-size guards (`n >= 15`).
   - *Unblocks:* An honest, reproducible quality gate without hand-labeling 100 logs or relying on disagreeing LLMs.
6. **Build advisory GitHub duplicate search + Markdown `report.py` and run 1 finding end-to-end** — *1 day.*
   - Record XiangShan SHA, NEMU SHA, dirty flag, minimal `.S`, repro command, and top 5 candidate GitHub issues.
   - *Unblocks:* v0.1.0 release with a real worked example in `examples/`.
7. **Stop / defer:**
   - **Stop** running more blind LLM-only confirmation rounds to decide the classifier gate.
   - **Do not build yet:** optional LLM plugin, Zaqal adapter, Spike pre-filter, operand-level simplification, or embedding-based duplicate search.

---

## E. Questions for the maintainer

1. **Do your `.S` findings have a predictable structure (prologue/setup, randomized body, trap handler/epilogue) emitted by your fuzzer?** If yes, block-ddmin can parse those sections directly instead of needing a full RISC-V assembly CFG parser.
2. **How many historical XiangShan issues/PRs do you have with preserved `.S` + difftest logs (both merged bugs and closed-invalid/not-a-bug)?** That determines whether the history-based benchmark covers both classes or needs synthetic artifacts on the `artifact` side.
3. **What is the fastest XiangShan `emu` config available for reduction (seconds per run)?** That determines how aggressive chunking, parallelism, and `--max-runs` budgets need to be from day one.
4. **Do you want `sift` to run directly on the ES-4060 fuzzing machine or only on synced samples on your Mac?** That decides whether `oracle.py` needs SSH/remote execution or only local subprocess calls.
