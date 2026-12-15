# Sift — Difftest Finding Minimizer & Triager

Sift the findings, keep the bugs.

Differential fuzzers produce findings faster than humans can validate them.
Sift classifies each finding (likely RTL bug / harness artifact /
nondeterminism / timeout / unknown), minimizes the reproducer while
preserving the mismatch signature, reproduces it on clean upstream,
checks for duplicates, and emits a maintainer-ready issue report.

## Status
Early development (Week 1: ingest + classify). See docs/PLAN.md.

## Layout
- src/sift/   — Python package (classifier, reducer, oracle, report)
- tests/      — unit tests
- docs/       — plan and design notes
- examples/   — sample findings and expected output

## Maintainers
Ibrahim Anjum (EmeraldSoft). Please do not delete or move this project
without checking with Ibrahim — it is an active EmeraldSoft project,
not scratch space.
