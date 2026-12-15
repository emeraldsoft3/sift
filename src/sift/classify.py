#!/usr/bin/env python3
"""Sift v0.1 — difftest finding classifier.

Reads a finding (.log and/or .S) and classifies it:
  artifact / nondeterminism / timeout / promising / unknown
Conservative: unknown is never auto-dismissed.
"""
import re, sys, json, pathlib

RULES = [
    ("artifact:uninitialized-memory", r"a5a5a5a5|5a5a5a5a"),
    ("artifact:smc-no-fencei", r"self.?modifying|fence\.i"),
    ("nondeterminism:wfi-timer", r"\bwfi\b|timer_interrupt|rvc_branch_wfi"),
    ("timeout", r"timeout|timed out|no commit|hang"),
    ("promising:reg-mismatch", r"reg(ister)?\s*(mismatch|diff)|gpr.*(expected|gold)"),
    ("promising:csr-mismatch", r"csr\s*(mismatch|diff)"),
    ("promising:pc-mismatch", r"pc\s*(mismatch|diff)"),
    ("promising:abort", r"ABORT at pc"),
]

def classify(text: str, name: str = "") -> dict:
    hits = []
    low = text.lower()
    for label, pat in RULES:
        if re.search(pat, text, re.I) or re.search(pat, name, re.I):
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
