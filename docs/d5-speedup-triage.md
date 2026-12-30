# D5 — Reducer speedup + top-cluster triage (2026-12-30)

## What landed

- **Parallel speculative ddmin** (`sift reduce --workers N`, default 1):
  the next N chunk-removal candidates of a pass are evaluated in
  parallel and the first interesting one in sequential order is
  accepted, so the accepted reduction matches sequential ddmin's first
  success. Cost: speculative runs after an early success still count
  against `--max-runs`. Cap N so reduction does not starve other work
  (oracle runs under `nice -n 10`).
- **Persistent oracle cache** (`--cache cache.json`): keyed by target
  signature + candidate text + namespace (emu SHA256, NEMU SHA256,
  config, cycles, ram-size from the pre-check metadata), so reruns and
  sibling findings in the same cluster reuse oracle answers for free,
  and a different emu never reuses stale answers.
- **Smallest representative per cluster** in the ingest summary
  (`representative`, `representative_lines`): reduce the cheapest
  member first; cache hits then help the rest of the cluster.
- **Known-pattern triage metadata**: mcause 4-vs-5 / 6-vs-7 signatures
  are tagged `xiangshan-mmio-mcause-5695` (unaligned MMIO access-fault
  vs misaligned, upstream #5695, load side fixed by PR #5700). Metadata
  only, never a verdict.
- **`--ram-size`** passthrough to emu (see measurement below: no gain
  on this corpus, kept as an option for other setups).

## Faster-emu test (ES-4060, fuzzers running, nice 10)

Representative of the largest unknown cluster (a3/load, 62 findings,
253 lines, mismatch at guest cycle 11,605), three variants in parallel:

| variant | result | wall |
|---|---|---|
| default `-C 45000` | same a3 mismatch | 196 s |
| `--ram-size 128MB` | same a3 mismatch | 196 s |
| `-C 15000` | same a3 mismatch | 196 s |

Per-run cost is not cycle- or RAM-bound at this scale; it is emu
simulation throughput under load. Three parallel runs finished in the
time of ~1.7 sequential runs (~110-127 s each alone), so parallelism
buys throughput, not latency, and each run gets slower. Workers=2-3 is
the practical cap beside the six fuzzers; more would starve them.

## Top-cluster triage (full corpus, 2026-12-30)

1,344 logs, 46 clusters (unchanged counts: the corpus dirs are the
same five). Largest clusters:

1. mcause 6-vs-7 (106) and 4-vs-5 (76) — known MMIO pattern #5695.
   Together 182 findings (13.5%) that should never reach a human.
   The neura fuzzers already filter these; the main corpus predates
   the filter.
2. Per-register load mismatches (a3 62, s10 62, s4 61, s6 59, a7 58,
   ...): one cross-boundary store-to-load forwarding class split by
   destination register. The signature is too coarse to count root
   causes; these are probably one or a few bugs, not twenty.

Duplicate check for the forwarding class: upstream #6704 (load
overlapping the lower part of a cross-16B store reads stale data,
kunminghu-v3, with root-cause analysis and a proposed patch) and
#6813/#6822 (cross-page variant, fix linked) describe the same
mechanism family. Our emu is a 2026-12-09 build, so a still-failing
reduction here does **not** prove the bug is open upstream; clean
current-HEAD reproduction is required before any report, and #6704
must be ruled in/out first.

## Background reduction

The a3-cluster representative (253 lines) was reduced in the
background on ES-4060 with `--workers 3 --max-runs 15 --timeout 300`
and the persistent cache, against the existing Dec-9 emu with
`--allow-dirty` recorded — a mechanism/throughput benchmark, not
clean-upstream evidence. Pre-check reproduced the a3/load signature
in 147 s. Reduction: **253 -> 152 lines, 202 -> 101 reducible
units**, budget exhausted at 15 oracle runs, ~21 min wall including
the pre-check (sequential estimate at the measured per-run cost:
~35 min). The reduced case and cache stay on ES-4060
(`~/xs-dev/sift-work/run/`); rerunning with a larger budget reuses
all 15 cached answers. Minimal convergence is still not claimed:
half the units remain and each further batch costs ~3-4 min.

## Tests

43/43 (4 new: parallel ddmin overlap + same result, persistent cache
across reducers + namespace isolation, known-pattern tag +
representative selection, ram-size option). Plain assert runner;
pytest is not installed on the Mac.
