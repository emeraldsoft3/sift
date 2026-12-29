"""Block-ddmin reducer preserving a PC-independent signature.

Assembly-aware partitioning: labels, directives, the trap handler, the
done/epilogue block and the whole .data section are protected and never
removed. Only instruction lines in .text before done_test/trap_handler
are reducible units. Removing a setup instruction is allowed to be
*tried* -- the oracle predicate rejects it if the signature changes --
which is safer than hand-maintaining a setup/body split per fuzzer
template.

Predicate: the oracle run must fail with the *same signature key*
(mismatch kind, register/CSR class, op class, cause -- no PC, no exact
values). "Still fails somehow" is not interesting.

Budget: --max-runs caps oracle calls (cache hits are free); the smallest
interesting text found so far is always returned, even if the budget
runs out mid-ddmin. Per-run timeout is the oracle's.
"""
import hashlib
import re

_LABEL = re.compile(r"^\s*[A-Za-z_.$][\w.$]*:\s*(#.*)?$")
_PROTECTED_LABELS = ("done_test", "trap_handler", "handle_interrupt")


def partition(asm_text):
    """Return (lines, removable_indices)."""
    lines = asm_text.splitlines()
    removable = []
    in_text = True
    protected_region = False
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith(".section"):
            in_text = ".text" in s
            if not in_text:
                protected_region = True
            continue
        if any(s.startswith(lbl + ":") for lbl in _PROTECTED_LABELS):
            protected_region = True
        if protected_region or not in_text:
            continue
        if not s or s.startswith("#") or s.startswith("."):
            continue
        if _LABEL.match(line):
            continue
        removable.append(i)
    return lines, removable


def _render(lines, removable, keep):
    keep = set(keep); removable = set(removable)
    return "\n".join(l for i, l in enumerate(lines)
                     if i not in removable or i in keep) + "\n"


class Reducer:
    def __init__(self, oracle, target_key, max_runs=40, timeout=None):
        self.oracle = oracle
        self.target_key = target_key
        self.max_runs = int(max_runs)
        self.timeout = timeout
        self.runs = 0
        self.cache_hits = 0
        self.cache = {}
        self.budget_exhausted = False

    def interesting(self, asm_text):
        h = hashlib.sha256(asm_text.encode()).hexdigest()
        if h in self.cache:
            self.cache_hits += 1
            return self.cache[h]
        if self.runs >= self.max_runs:
            self.budget_exhausted = True
            return False
        self.runs += 1
        result = self.oracle.run(asm_text, timeout=self.timeout)
        ok = result.interesting_key == self.target_key
        self.cache[h] = ok
        return ok

    def reduce(self, asm_text):
        lines, removable = partition(asm_text)
        units = list(removable)
        best = list(units)

        def test(keep):
            return self.interesting(_render(lines, removable, keep))

        # Classic ddmin over removable units.
        n = 2
        while len(best) >= 2 and not self.budget_exhausted:
            chunk = (len(best) + n - 1) // n
            reduced = False
            i = 0
            while i < len(best) and not self.budget_exhausted:
                candidate = best[:i] + best[i + chunk:]
                if candidate and test(candidate):
                    best = candidate
                    n = max(n - 1, 2)
                    reduced = True
                    # retry same offset: list shrank under us
                else:
                    i += chunk
            if not reduced:
                if n >= len(best):
                    break
                n = min(n * 2, len(best))
        # Final single-unit sweep if budget remains.
        i = 0
        while i < len(best) and not self.budget_exhausted:
            candidate = best[:i] + best[i + 1:]
            if candidate and test(candidate):
                best = candidate
            else:
                i += 1
        return {
            "asm": _render(lines, removable, best),
            "original_units": len(units),
            "reduced_units": len(best),
            "original_lines": len(lines),
            "reduced_lines": len(_render(lines, removable, best).splitlines()),
            "oracle_runs": self.runs,
            "cache_hits": self.cache_hits,
            "max_runs": self.max_runs,
            "budget_exhausted": self.budget_exhausted,
            "target_key": self.target_key,
        }
