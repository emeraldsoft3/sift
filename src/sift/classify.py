#!/usr/bin/env python3
"""Sift v0.1 — difftest finding classifier.

Reads a finding log and classifies it:
  artifact / nondeterminism / timeout / promising / unknown
Conservative: unknown is never auto-dismissed.

Day 3 fix (2026-12-19): classify the log only. Classifying .S+log
together fired artifact:uninitialized-memory on 90/90 Day 2 findings,
because every .S contains harness data fill `.8byte 0xa5a5a5a55a5a5a5a`.
The a5 pattern in the *source* proves nothing; it only matters when it
shows up as a *differing value* in the difftest log. So: source text is
never scanned, and in the log a5/5a counts as artifact evidence only on
a mismatch/diff line, not anywhere it merely appears.
"""
import re, sys, json, pathlib

A5 = re.compile(r"a5a5a5a5|5a5a5a5a", re.I)
MISMATCH_LINE = re.compile(
    r"mismatch|diff|expected|gold|actual|\bdut\b|\bref\b|abort", re.I)

RULES = [
    ("artifact:smc-no-fencei", r"self.?modifying|fence\.i"),
    ("nondeterminism:wfi-timer", r"\bwfi\b|timer_interrupt|rvc_branch_wfi"),
    ("timeout", r"timeout|timed out|no commit|hang"),
    ("promising:reg-mismatch", r"reg(ister)?\s*(mismatch|diff)|gpr.*(expected|gold)"),
    ("promising:csr-mismatch", r"csr\s*(mismatch|diff)"),
    ("promising:pc-mismatch", r"pc\s*(mismatch|diff)"),
    ("promising:abort", r"ABORT at pc"),
]


def a5_in_differing_value(log_text: str) -> bool:
    """True only if an a5/5a fill pattern sits on a mismatch/diff line."""
    for line in log_text.splitlines():
        if A5.search(line) and MISMATCH_LINE.search(line):
            return True
    return False


def classify(log_text: str, name: str = "", source_text: str = "") -> dict:
    """Classify from the log. source_text (.S) is accepted for API
    compatibility but deliberately NOT scanned — that was the Day 2 flaw."""
    hits = []
    if a5_in_differing_value(log_text):
        hits.append("artifact:uninitialized-memory")
    for label, pat in RULES:
        if re.search(pat, log_text, re.I) or re.search(pat, name, re.I):
            hits.append(label)
    kinds = {h.split(":")[0] for h in hits}
    if "promising" in kinds and "artifact" not in kinds:
        verdict = "promising"
    elif "artifact" in kinds:
        verdict = "artifact-likely"
    elif "timeout" in kinds or "nondeterminism" in kinds:
        verdict = "nondeterminism/timeout"
    else:
        verdict = "unknown"
    return {"file": name, "verdict": verdict, "rules": hits}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        path = pathlib.Path(p)
        print(json.dumps(classify(path.read_text(errors="ignore"), path.name)))
