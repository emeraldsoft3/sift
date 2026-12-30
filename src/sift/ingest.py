"""Structured signature extraction and local deduplication."""
import collections
import hashlib
import json
import pathlib
import re

from .classify import classify, _diffs, _trace, _decode_access, CBO_INVAL_SYNC, REG_NUM


def signature(log_text):
    """PC-independent mismatch signature.

    Deliberately excludes PC and exact right/wrong values: reduction
    shifts PCs and changes values, but must preserve mismatch kind,
    register/CSR class, op class and exception cause.
    """
    diffs = _diffs(log_text)
    entries = _trace(log_text)
    d = diffs[0] if diffs else {}
    reg = (d.get("reg") or "none").lower()
    kind = ("csr" if reg.endswith("cause")
            or reg in ("mtval", "stval", "mepc", "sepc")
            else ("gpr" if d else "none"))
    cause = None
    if reg.endswith("cause") and d:
        cause = [d["right"] & 0xfff, d["wrong"] & 0xfff]
    op = "none"
    rn = REG_NUM.get(reg)
    if rn is not None:
        for e in reversed(entries):
            if e["wen"] and e["dst"] == rn:
                a = _decode_access(e["inst"])
                op = a[0] if a else "alu"
                break
    sig = {"mismatch_kind": kind, "reg": reg, "op_class": op,
           "cause": cause,
           "cbo_sync": bool(CBO_INVAL_SYNC.search(log_text)),
           "timeout": bool(re.search(r"\b(timeout|timed out|no commit)\b",
                                     log_text, re.I))}
    sig["key"] = hashlib.sha256(
        json.dumps(sig, sort_keys=True).encode()).hexdigest()[:16]
    # Known XiangShan pattern, triage metadata only (never a verdict):
    # unaligned MMIO access, mcause misaligned (4/6) vs access fault
    # (5/7), upstream issue #5695. Neura fuzzers already filter it;
    # main-corpus findings still carry it.
    sig["known_pattern"] = (
        "xiangshan-mmio-mcause-5695" if cause in ([4, 5], [6, 7])
        else None)
    return sig


_CATEGORY = re.compile(r"failing_(?:v\d+_|\d+_)+([a-z].*)$")


def category_of(path):
    """Fuzzer template name from filename -- metadata only, never a
    verdict input (filename leakage was a D1 bug)."""
    m = _CATEGORY.match(pathlib.Path(path).stem)
    return m.group(1) if m else "unknown"


def ingest(paths):
    rows, clusters = [], {}
    for p in paths:
        text = pathlib.Path(p).read_text(errors="ignore")
        c = classify(text, pathlib.Path(p).name)
        s = signature(text)
        row = {"file": str(p), "category": category_of(p),
               "verdict": c["verdict"], "rules": c["rules"],
               "signature": s}
        rows.append(row)
        clusters.setdefault(s["key"], []).append(str(p))
    return rows, clusters


def summarize(rows, clusters, top=10):
    verdicts = collections.Counter(r["verdict"] for r in rows)
    categories = collections.Counter(r["category"] for r in rows)
    by_key = {}
    for r in rows:
        by_key.setdefault(r["signature"]["key"], r)
    ranked = sorted(clusters.items(), key=lambda kv: -len(kv[1]))

    def representative(paths):
        """Smallest paired .S in the cluster: cheapest to reduce first;
        cluster cache hits then help its siblings."""
        best = None
        for f in paths:
            asm = pathlib.Path(f).with_suffix(".S")
            try:
                lines = len(asm.read_text(errors="ignore").splitlines())
            except OSError:
                continue
            if best is None or lines < best[1]:
                best = (str(asm), lines)
        return best

    return {
        "findings": len(rows),
        "clusters": len(clusters),
        "verdicts": dict(sorted(verdicts.items())),
        "categories": dict(categories.most_common()),
        "cluster_sizes": sorted((len(v) for v in clusters.values()),
                                 reverse=True),
        "top_clusters": [
            {"key": k, "size": len(v),
             "signature": {kk: vv for kk, vv in
                           by_key[k]["signature"].items() if kk != "key"},
             "verdicts": dict(collections.Counter(
                 r["verdict"] for r in rows
                 if r["signature"]["key"] == k)),
             "example": v[0],
             "representative": (representative(v) or [None, None])[0],
             "representative_lines": (representative(v)
                                      or [None, None])[1]}
            for k, v in ranked[:top]
        ],
    }
