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

Speed: with workers > 1, the next `workers` chunk-removal candidates of
a pass are evaluated speculatively in parallel and the first interesting
one (in sequential order) is accepted, so the accepted reduction is the
same one sequential ddmin would pick first; the cost is that speculative
runs after an early success still count against --max-runs. Cap workers
so reduction does not starve other work on the machine. A persistent
JSON cache (cache_path) keyed by target signature + candidate text +
caller-supplied namespace (emu/ref identity) makes reruns and other
findings in the same cluster reuse earlier oracle answers for free.
"""
import concurrent.futures
import hashlib
import json
import pathlib
import re
import threading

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
    def __init__(self, oracle, target_key, max_runs=40, timeout=None,
                 workers=1, cache_path=None, cache_namespace=""):
        self.oracle = oracle
        self.target_key = target_key
        self.max_runs = int(max_runs)
        self.timeout = timeout
        self.workers = max(1, int(workers))
        self.cache_path = pathlib.Path(cache_path) if cache_path else None
        self.cache_namespace = str(cache_namespace)
        self.runs = 0
        self.cache_hits = 0
        self.cache = {}
        self.budget_exhausted = False
        self._lock = threading.Lock()
        if self.cache_path and self.cache_path.exists():
            try:
                data = json.loads(self.cache_path.read_text())
                if isinstance(data, dict):
                    self.cache = {str(k): bool(v) for k, v in data.items()}
            except (OSError, ValueError):
                self.cache = {}

    def _key(self, asm_text):
        h = hashlib.sha256()
        h.update(self.cache_namespace.encode()); h.update(b"\0")
        h.update(str(self.target_key).encode()); h.update(b"\0")
        h.update(asm_text.encode())
        return h.hexdigest()

    def _save_cache(self):
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.cache, sort_keys=True) + "\n")
            tmp.replace(self.cache_path)
        except OSError:
            pass

    def interesting(self, asm_text):
        return self.interesting_batch([asm_text])[0]

    def interesting_batch(self, texts):
        """Evaluate candidates, speculatively in parallel if workers > 1.

        Budget is allocated in input order; cache hits are free and do
        not consume budget. Candidates beyond the budget return False
        and set budget_exhausted. The oracle must be thread-safe when
        workers > 1 (XiangShanOracle is: one temp dir per run).
        """
        results = [False] * len(texts)
        pending = {}  # index -> cache key, first occurrence only
        seen = {}
        for i, text in enumerate(texts):
            h = self._key(text)
            if h in seen:
                results[i] = None  # fill from first occurrence below
                continue
            seen[h] = i
            with self._lock:
                if h in self.cache:
                    self.cache_hits += 1
                    results[i] = self.cache[h]
                elif self.runs >= self.max_runs:
                    self.budget_exhausted = True
                    results[i] = False
                else:
                    self.runs += 1
                    pending[i] = h
        if pending:
            def run_one(item):
                i, h = item
                result = self.oracle.run(texts[i], timeout=self.timeout)
                return i, h, result.interesting_key == self.target_key
            if self.workers > 1 and len(pending) > 1:
                with concurrent.futures.ThreadPoolExecutor(
                        max_workers=min(self.workers, len(pending))) as ex:
                    outcomes = list(ex.map(run_one, pending.items()))
            else:
                outcomes = [run_one(item) for item in pending.items()]
            with self._lock:
                for i, h, ok in outcomes:
                    self.cache[h] = ok
                    results[i] = ok
            self._save_cache()
        for i, text in enumerate(texts):
            if results[i] is None:
                results[i] = results[seen[self._key(text)]]
        return results

    def reduce(self, asm_text):
        lines, removable = partition(asm_text)
        units = list(removable)
        best = list(units)

        def render(keep):
            return _render(lines, removable, keep)

        def evaluate(candidates):
            flags = [False] * len(candidates)
            live = [j for j, c in enumerate(candidates) if c]
            if live:
                got = self.interesting_batch([render(candidates[j])
                                              for j in live])
                for j, ok in zip(live, got):
                    flags[j] = ok
            return flags

        # Classic ddmin over removable units. Each pass generates the
        # chunk-removal candidates in order and evaluates them in
        # batches of `workers`; the first interesting candidate in
        # order is accepted, exactly as sequential ddmin would.
        n = 2
        while len(best) >= 2 and not self.budget_exhausted:
            chunk = (len(best) + n - 1) // n
            starts = list(range(0, len(best), chunk))
            reduced = False
            pos = 0
            while pos < len(starts) and not self.budget_exhausted:
                batch = starts[pos:pos + self.workers]
                candidates = [best[:i] + best[i + chunk:] for i in batch]
                flags = evaluate(candidates)
                hit = next((j for j, c in enumerate(candidates)
                            if c and flags[j]), None)
                if hit is not None:
                    best = candidates[hit]
                    n = max(n - 1, 2)
                    reduced = True
                    break  # restart pass on the shrunken list
                pos += len(batch)
            if not reduced and not self.budget_exhausted:
                if n >= len(best):
                    break
                n = min(n * 2, len(best))
        # Final single-unit sweep if budget remains.
        i = 0
        while i < len(best) and not self.budget_exhausted:
            batch = list(range(i, min(i + self.workers, len(best))))
            candidates = [best[:j] + best[j + 1:] for j in batch]
            flags = evaluate(candidates)
            hit = next((j for j, c in enumerate(candidates)
                        if c and flags[j]), None)
            if hit is not None:
                best = candidates[hit]
                i = batch[hit]  # retry same offset: list shrank
            else:
                i += len(batch)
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
            "workers": self.workers,
            "target_key": self.target_key,
        }
