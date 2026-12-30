# Sift — Difftest Finding Minimizer & Triager

*Sift the findings, keep the bugs.*

Differential fuzzers produce findings faster than humans can validate
them. Most are not reportable bugs: harness artifacts (uninitialized
memory, self-modifying code without `fence.i`, WFI/timer
nondeterminism, MMIO differences), duplicates, or timeouts. Reporting an
unvalidated finding costs maintainer trust — and duplicates/disputed
bugs are the top rejection cause in open hardware projects.

Sift takes a failing test (`.S` / ELF) plus its difftest log and
produces:

1. **Classification** — likely RTL bug / harness artifact /
   nondeterminism / timeout / unknown, with the rule that fired.
   Conservative: unknown is never auto-dismissed.
2. **Minimized reproducer** — the smallest instruction sequence that
   still triggers the same mismatch signature.
3. **Clean-upstream reproduction** — pass/fail on current upstream
   HEAD, not a stale local branch.
4. **Duplicate check** — search terms and candidate existing
   issues/PRs.
5. **Maintainer-ready issue** — filled bug-report template with branch,
   commit, environment, expected vs actual, and first diverging
   PC/register.

Built in the open for the RISC-V community (XiangShan adapter first,
generic oracle interface so other cores can plug in). Apache-2.0.

## Status

Early development. Classifier, ingest/local dedup, CLI, XiangShan
oracle, clean-upstream pre-check and signature-preserving block-ddmin
reducer work (see docs/d4-reducer.md); duplicate check and report
generator are next. The classifier gate is LLM-judged, not human, and
currently undecidable from LLM judging alone (docs/llm-judged-gate.md). See [docs/ROADMAP.md](docs/ROADMAP.md) for the
phase plan with day-by-day tasks and exit criteria, and
[docs/PLAN.md](docs/PLAN.md) for the original design.

## Quickstart

```sh
git clone https://github.com/emeraldsoft3/sift.git
cd sift

# Classify a finding (log and/or assembly):
pip install -e .
sift classify path/to/finding.log
sift ingest path/to/findings/ --out findings.jsonl --summary-out summary.json
# Clean-upstream pre-check (1 run) and reduction (pre-check + ddmin):
sift reproduce case.S --log case.log --emu /path/emu --ref /path/nemu.so \
  --linker t.ld --repo /path/XiangShan --config MinimalConfig
sift reduce case.S --log case.log --emu /path/emu --ref /path/nemu.so \
  --linker t.ld --max-runs 40 --timeout 180 --workers 3 \
  --cache oracle-cache.json --out case.min.S
# {"file": "finding.log", "verdict": "artifact-likely", "rules": ["artifact:uninitialized-memory"]}

# Run the tests (pytest is a dev-only dependency):
pip3 install pytest
python3 -m pytest tests/ -q
```

Requires Python 3.9+. No third-party runtime dependencies.

## Layout

- `src/sift/` — Python package (classifier, reducer, oracle, report)
- `tests/` — unit tests
- `docs/` — [roadmap](docs/ROADMAP.md), plan, design notes, weekly reports
- `examples/` — sample findings and expected output

## Contributing

Issues and PRs are welcome — especially classifier rules learned from
real difftest rejections (document the rejection that taught the rule),
oracle adapters for other RISC-V cores, and reducer improvements.
Please keep the conservative-classification principle: when in doubt,
`unknown`, never auto-dismissed.

## License

Apache-2.0. See [LICENSE](LICENSE).

## Maintainers

Ibrahim Anjum (EmeraldSoft).
