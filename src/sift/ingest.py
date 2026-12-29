"""Structured signature extraction and local deduplication."""
import hashlib, json, pathlib, re
from .classify import classify,_diffs,_trace,_decode_access,CBO_INVAL_SYNC
def signature(log_text):
    diffs=_diffs(log_text); entries=_trace(log_text)
    d=diffs[0] if diffs else {}
    reg=(d.get("reg") or "none").lower()
    kind="csr" if reg.endswith("cause") or reg in ("mtval","stval","mepc","sepc") else ("gpr" if d else "none")
    cause=None
    if reg.endswith("cause") and d: cause=[d["right"]&0xfff,d["wrong"]&0xfff]
    op="none"
    # Last writer op class for diff reg, PC-independent.
    from .classify import REG_NUM
    rn=REG_NUM.get(reg)
    if rn is not None:
        for e in reversed(entries):
            if e["wen"] and e["dst"]==rn:
                a=_decode_access(e["inst"]); op=a[0] if a else "alu"; break
    sig={"mismatch_kind":kind,"reg":reg,"op_class":op,"cause":cause,
         "cbo_sync":bool(CBO_INVAL_SYNC.search(log_text)),
         "timeout":bool(re.search(r"\b(timeout|timed out|no commit)\b",log_text,re.I))}
    sig["key"]=hashlib.sha256(json.dumps(sig,sort_keys=True).encode()).hexdigest()[:16]
    return sig
def ingest(paths):
    rows=[]; clusters={}
    for p in paths:
        text=pathlib.Path(p).read_text(errors="ignore")
        c=classify(text,pathlib.Path(p).name); s=signature(text)
        row={"file":str(p),"verdict":c["verdict"],"rules":c["rules"],"signature":s}
        rows.append(row); clusters.setdefault(s["key"],[]).append(str(p))
    return rows,clusters
