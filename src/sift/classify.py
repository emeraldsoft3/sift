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

Trace-overlap fix (2026-12-29): the 2026-12-26 fill suppression compared
preceding stores with the rs1 of the trace line marked `<--`, but that
line is usually a later handler instruction, not the mismatching load.
Now the commit trace is decoded: the mismatching load is identified by
destination register + wrong value from the diff line, and a preceding
store with the same base register and an overlapping offset range (with
no intervening write to that base register) makes the finding
promising:store-load-overlap. Fill bytes are then stale pre-initialized
buffer contents after a dropped store, never artifact evidence. Without
a commit trace (e.g. truncated log), the fill rule still fires.

The one genuine artifact pattern found in the confirmation set is
Difftest's CBO.INVAL GoldenMem sync desync, which is its own rule and
takes precedence over the overlap rule.
"""
import re, sys, json, pathlib

A5 = re.compile(r"a5a5a5a5|5a5a5a5a", re.I)
MISMATCH_LINE = re.compile(
    r"mismatch|diff|expected|gold|actual|\bdut\b|\bref\b|abort", re.I)
CBO_INVAL_SYNC = re.compile(
    r"Sync GoldenMem using refill Data from DUT \(Because of CBO\.INVAL\)",
    re.I)

RULES = [
    ("artifact:smc-no-fencei", r"self.?modifying|fence\.i"),
    ("nondeterminism:wfi-timer", r"\bwfi\b|timer_interrupt|rvc_branch_wfi"),
    ("timeout", r"timeout|timed out|no commit|hang"),
    ("promising:reg-mismatch", r"reg(ister)?\s*(mismatch|diff)|gpr.*(expected|gold)"),
    ("promising:csr-mismatch", r"csr\s*(mismatch|diff)"),
    ("promising:pc-mismatch", r"pc\s*(mismatch|diff)"),
    ("promising:abort", r"ABORT at pc"),
]

COMMIT = re.compile(
    r"commit pc ([0-9a-f]+) inst ([0-9a-f]+) wen (\d+) dst (\d+) "
    r"data ([0-9a-f]+)(.*)", re.I)
DIFF = re.compile(
    r"^\s*(\w+) different at pc = 0x[0-9a-f]+, right = 0x[0-9a-f]+, "
    r"wrong = 0x([0-9a-f]+)", re.I | re.M)

_REG_NAMES = (
    "zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 "
    "s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6").split()
REG_NUM = {name: i for i, name in enumerate(_REG_NAMES)}
REG_NUM["fp"] = 8
REG_NUM.update({f"x{i}": i for i in range(32)})

_LOAD_WIDTHS = {0: 1, 1: 2, 2: 4, 3: 8, 4: 1, 5: 2, 6: 4}   # lb..lwu
_STORE_WIDTHS = {0: 1, 1: 2, 2: 4, 3: 8}                    # sb..sd


def _sign12(value: int) -> int:
    return value - 0x1000 if value >= 0x800 else value


def _decode_access(inst: int):
    """Decode a scalar load/store: (kind, base rs1, offset, width)."""
    opcode = inst & 0x7F
    funct3 = (inst >> 12) & 0x7
    rs1 = (inst >> 15) & 0x1F
    if opcode == 0x03 and funct3 in _LOAD_WIDTHS:
        return ("load", rs1, _sign12(inst >> 20), _LOAD_WIDTHS[funct3])
    if opcode == 0x23 and funct3 in _STORE_WIDTHS:
        imm = ((inst >> 25) << 5) | ((inst >> 7) & 0x1F)
        return ("store", rs1, _sign12(imm), _STORE_WIDTHS[funct3])
    return None


def _trace(log_text: str):
    entries = []
    for line in log_text.splitlines():
        m = COMMIT.search(line)
        if m:
            entries.append({
                "inst": int(m.group(2), 16),
                "wen": int(m.group(3)),
                "dst": int(m.group(4)),
                "data": int(m.group(5), 16),
            })
    return entries


def store_load_overlap(log_text: str) -> bool:
    """True if the mismatching load overlaps a preceding store.

    The mismatching load is the trace entry whose destination register
    and written data match a diff line's register and wrong value.
    A preceding store counts only with the same base register, an
    overlapping [offset, offset+width) range, and no intervening
    write to the base register (which could have moved the buffer).
    """
    entries = _trace(log_text)
    if not entries:
        return False
    for reg_name, wrong_hex in DIFF.findall(log_text):
        reg = REG_NUM.get(reg_name.lower())
        if reg is None:
            continue
        wrong = int(wrong_hex, 16)
        for idx, entry in enumerate(entries):
            access = _decode_access(entry["inst"])
            if not access or access[0] != "load":
                continue
            if not entry["wen"] or entry["dst"] != reg:
                continue
            if entry["data"] != wrong:
                continue
            _, base, load_off, load_width = access
            for j in range(idx - 1, -1, -1):
                prev = entries[j]
                if prev["wen"] and prev["dst"] == base:
                    break  # base register rewritten: earlier stores stale
                store = _decode_access(prev["inst"])
                if not store or store[0] != "store" or store[1] != base:
                    continue
                _, _, store_off, store_width = store
                if (store_off < load_off + load_width
                        and load_off < store_off + store_width):
                    return True
    return False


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
    cbo_sync = bool(CBO_INVAL_SYNC.search(log_text))
    overlap = store_load_overlap(log_text)
    if cbo_sync:
        hits.append("artifact:cbo-inval-goldenmem-sync")
    elif overlap:
        hits.append("promising:store-load-overlap")
    if a5_in_differing_value(log_text) and not overlap and not cbo_sync:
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
