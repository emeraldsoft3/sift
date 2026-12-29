# D4 — Reducer, oracle, upstream pre-check (2026-12-29)

Neon review priority D4, after D1-D3 (classifier fixes, ingest/dedup,
packaging/CLI). Pipeline order per that review: ingest + local dedup
first, clean-upstream pre-check (1 run) before reduction, then
signature-preserving block-ddmin. No LLM plugin, no operand
simplification, no embedding dedup.

## What landed

- `src/sift/oracle.py` — one-method oracle interface
  (`run(asm_text) -> RunResult`) and `XiangShanOracle`, mirroring the
  bug_hunt fuzzer invocation exactly: clang riscv64-unknown-elf
  (rv64imafdc + zba/zbb/zbc/zbs/zicbom/zicboz/zicond/zfh, lp64d,
  -mno-relax), `ld.lld -T t.ld`, `llvm-objcopy -O binary`,
  `emu -i case.bin --diff <nemu.so> -C 45000`, under `nice -n 10` so
  reduction does not starve running fuzzers.
- `src/sift/reproduce.py` — clean-upstream pre-check. Caller supplies a
  prebuilt emu/NEMU; Sift never builds or fetches. Metadata recorded:
  repo URL, commit, branch, dirty flag + files, config name, emu and
  NEMU SHA256, exact command, duration, signature. A dirty checkout is
  rejected unless `--allow-dirty` (recorded). Limit, stated plainly: a
  still-failing run proves emu and NEMU disagree, not which is wrong.
- `src/sift/reduce.py` — block-ddmin over instruction lines in `.text`
  before `done_test`/`trap_handler`. Labels, directives, epilogue,
  trap handler and the whole `.data` section are protected. Predicate:
  same PC-independent signature key (mismatch kind, register/CSR, op
  class, cause — no PC, no exact values). `--max-runs` caps oracle
  calls (cache hits free); per-run `--timeout`; smallest interesting
  text so far is always written, even on budget exhaustion.
- `sift reproduce` / `sift reduce` CLI. `reduce` always runs the
  pre-check first and refuses to reduce a case that does not reproduce
  on the supplied emu.
- Ingest summary: verdict/category counts and top signature clusters
  (`--summary-out`), category from filename as metadata only.

## Full-corpus ingest (ES-4060, 2026-12-29)

All five findings dirs (main + neura_f1-f4), read-only, fuzzers
untouched: **1,344 logs -> 46 signature clusters** in ~7 s.
Verdicts: promising 1,328, unknown 10, artifact-likely 3,
nondeterminism/timeout 3. Categories: cross_boundary_lsq 995,
timer_interrupt_jitter 125, sdtrig_pmp 111, bpu_page_boundary 102,
rest <=3 each. Largest clusters: mcause 6-vs-7 (106) and 4-vs-5 (76)
— the known misaligned-MMIO mcause class — then per-register load
mismatches (50-62 each).

Honest limits: the signature is coarse (register-level), so 46 clusters
understate distinct root causes; and 98.8% "promising" means the
classifier is a weak filter on this corpus, not that 1,328 real bugs
exist. Dedup value is workload sizing, not bug counting.

## Real-finding benchmark

One real finding, ES-4060, existing emu (built 2026-12-09) + NEMU
ready-to-run, fuzzers running, oracle under `nice -n 10`:
`neura_f1/failing_v3_20275120_97_cross_boundary_lsq` (266 lines,
signature gpr/load/s10, store-load-overlap rule).

- Pre-check: reproduced with the original signature key in **127 s**.
  At `--timeout 60` it timed out; at `--cycles 10000` it did not
  reproduce (mismatch needs more cycles) and still took 125 s, so
  per-run cost is not cycle-count-bound at this scale. The checkout
  was dirty (submodules) and `--allow-dirty` was used and recorded;
  this was a benchmark against the existing emu, **not** clean-upstream
  evidence.
- Reduce, `--max-runs 6 --timeout 180`: **215 -> 162 reducible units**
  (266 -> 213 lines), budget exhausted, ~17 min wall including the
  pre-check. The first chunk removals already shrink the case, but at
  ~2-3 min per oracle run under fuzzer load, a full ddmin to a minimal
  case is an hours-scale, budget-capped background job, not an
  interactive one. That is the honest D4 limit: mechanism proven on a
  real finding, minimal-case convergence not yet demonstrated.
  Levers not yet built: parallel interestingness checks across cores,
  a faster/minimal emu config, and signature caching across findings
  in the same cluster.

## Tests

Synthetic-oracle tests (`tests/test_reduce.py`): partition protection,
ddmin keeps only the signature pair, wrong-signature rejection,
max-runs budget, cache, PC-independent signature, oracle command
shape, missing-tool build error, pre-check expect-key, dirty-repo
rejection, ingest summary/category. Full suite 39/39.
