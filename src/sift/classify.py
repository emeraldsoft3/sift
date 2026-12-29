#!/usr/bin/env python3
"""Sift difftest finding classifier.

Log-only, conservative: unknown is never auto-dismissed. Filename and
source text are metadata only and never scanned for verdict rules.
Precedence: artifact > nondeterminism/timeout > promising > unknown,
except a proven store-load overlap is promising and fill bytes alone
on a truncated log are unknown, not artifact.
"""
import re, sys, json, pathlib

A5 = re.compile(r"a5a5|5a5a", re.I)
CBO_INVAL_SYNC = re.compile(r"Sync GoldenMem using refill Data from DUT \(Because of CBO\.INVAL\)", re.I)
COMMIT = re.compile(r"commit pc ([0-9a-f]+) inst ([0-9a-f]+) wen (\d+) dst (\d+) data ([0-9a-f]+)(.*)", re.I)
DIFF = re.compile(r"^\s*(\w+) different at pc = 0x([0-9a-f]+), right = 0x([0-9a-f]+), wrong = 0x([0-9a-f]+)", re.I|re.M)
_REG_NAMES=("zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6").split()
REG_NUM={n:i for i,n in enumerate(_REG_NAMES)}; REG_NUM["fp"]=8; REG_NUM.update({f"x{i}":i for i in range(32)})
_LOAD_WIDTHS={0:1,1:2,2:4,3:8,4:1,5:2,6:4}; _STORE_WIDTHS={0:1,1:2,2:4,3:8}
def _sign(v,bits): return v-(1<<bits) if v>>(bits-1) else v

def _decode_access(inst):
    """(kind, base, offset, width, dst_or_None). Scalar, FP, AMO/SC, RVC."""
    if inst & 3 != 3:  # compressed
        op=inst&3; f3=(inst>>13)&7
        # c.lw/c.sw quadrant0 funct3 2/6; c.ld/c.sd 3/7 (RV64)
        if op==0 and f3 in (2,3,6,7):
            width=4 if f3 in (2,6) else 8
            rs1=8+((inst>>7)&7); rd=8+((inst>>2)&7)
            if width==4: off=(((inst>>10)&7)<<3)|(((inst>>6)&1)<<2)|(((inst>>5)&1)<<6)
            else: off=(((inst>>10)&7)<<3)|(((inst>>5)&3)<<6)
            return ("load" if f3 in (2,3) else "store",rs1,off,width,rd if f3 in (2,3) else None)
        # c.lwsp/c.ldsp quadrant2 funct3 2/3; c.swsp/c.sdsp 6/7, base sp
        if op==2 and f3 in (2,3,6,7):
            width=4 if f3 in (2,6) else 8; rd=(inst>>7)&31
            if width==4: off=(((inst>>2)&3)<<6)|(((inst>>12)&1)<<5)|(((inst>>4)&7)<<2)
            else: off=(((inst>>2)&7)<<6)|(((inst>>12)&1)<<5)|(((inst>>5)&3)<<3)
            if f3 in (6,7): off=(((inst>>7)&3)<<6)|(((inst>>9)&15)<<2) if width==4 else (((inst>>7)&7)<<6)|(((inst>>10)&7)<<3)
            return ("load" if f3 in (2,3) else "store",2,off,width,rd if f3 in (2,3) else None)
        return None
    opcode=inst&0x7f; f3=(inst>>12)&7; rs1=(inst>>15)&31; rd=(inst>>7)&31
    if opcode in (0x03,0x07) and f3 in _LOAD_WIDTHS:
        return ("load",rs1,_sign(inst>>20,12),_LOAD_WIDTHS[f3],rd)
    if opcode in (0x23,0x27) and f3 in _STORE_WIDTHS:
        return ("store",rs1,_sign(((inst>>25)<<5)|((inst>>7)&31),12),_STORE_WIDTHS[f3],None)
    if opcode==0x2f and f3 in (2,3):  # AMO/SC: read+write, width by funct3
        return ("amo",rs1,0,4 if f3==2 else 8,rd)
    return None

def _trace(log):
    out=[]
    for line in log.splitlines():
        m=COMMIT.search(line)
        if m: out.append({"pc":int(m.group(1),16),"inst":int(m.group(2),16),"wen":int(m.group(3)),"dst":int(m.group(4)),"data":int(m.group(5),16)})
    return out

def _ref_regs(log):
    regs={}
    sec=log.split("REF Regs",1)[-1] if "REF Regs" in log else ""
    for name,val in re.findall(r"\b(zero|ra|sp|gp|tp|t[0-6]|s(?:[0-9]|1[01])|a[0-7])\s*:\s*0x([0-9a-f]+)",sec,re.I):
        regs[REG_NUM[name.lower()]]=int(val,16)
    return regs

def _effective(access,entry_idx,entries,ref):
    """EA if base provably unchanged since access, else None.
    REF dump is final state; valid only if no later trace write to base."""
    _,base,off,_,_=access
    if base==0: return off & ((1<<64)-1)
    if base not in ref: return None
    if any(e["wen"] and e["dst"]==base for e in entries[entry_idx+1:]): return None
    return (ref[base]+off) & ((1<<64)-1)

def store_load_overlap(log_text):
    entries=_trace(log_text); ref=_ref_regs(log_text)
    if not entries: return False
    for reg_name,_pc,right_hex,wrong_hex in DIFF.findall(log_text):
        reg=REG_NUM.get(reg_name.lower())
        if reg is None: continue
        wrong=int(wrong_hex,16)
        # Last writer of reg in trace must be the mismatching load.
        idx=None
        for i in range(len(entries)-1,-1,-1):
            e=entries[i]
            if e["wen"] and e["dst"]==reg:
                idx=i; break
        if idx is None: continue
        load_entry=entries[idx]; load=_decode_access(load_entry["inst"])
        if not load or load[0] not in ("load","amo") or load_entry["data"]!=wrong: continue
        load_ea=_effective(load,idx,entries,ref)
        for j in range(idx-1,-1,-1):
            prev=entries[j]; store=_decode_access(prev["inst"])
            if store and store[0] in ("store","amo"):
                store_ea=_effective(store,j,entries,ref)
                if load_ea is not None and store_ea is not None:
                    if store_ea < load_ea+load[3] and load_ea < store_ea+store[3]: return True
                elif store[1]==load[1]:
                    # Same base: offset overlap only if base not rewritten between.
                    if any(e["wen"] and e["dst"]==load[1] for e in entries[j+1:idx]): pass
                    elif store[2] < load[2]+load[3] and load[2] < store[2]+store[3]: return True
    return False

def _diffs(log):
    return [{"reg":r,"pc":int(pc,16),"right":int(right,16),"wrong":int(wrong,16)} for r,pc,right,wrong in DIFF.findall(log)]

def a5_in_differing_value(log_text):
    """Fill pattern in bytes that actually differ right vs wrong."""
    for d in _diffs(log_text):
        diff=d["right"]^d["wrong"]
        for shift in range(0,64,8):
            if (diff>>shift)&0xff:
                byte=(d["wrong"]>>shift)&0xff
                if byte in (0xa5,0x5a): return True
    # Legacy synthetic logs without structured diff line.
    if not _diffs(log_text):
        for line in log_text.splitlines():
            if re.search(r"mismatch|different|expected|gold|actual",line,re.I) and re.search(r"a5a5a5a5|5a5a5a5a",line,re.I): return True
    return False

def _smc_without_fencei(log):
    entries=_trace(log)
    if not entries: return bool(re.search(r"self.?modifying",log,re.I))
    pcs=[e["pc"] for e in entries]; lo,hi=min(pcs),max(pcs)+4; ref=_ref_regs(log)
    fence_seen=False
    for i,e in enumerate(entries):
        if e["inst"] & 0x707f == 0x100f: fence_seen=True
        a=_decode_access(e["inst"])
        if a and a[0] in ("store","amo"):
            ea=_effective(a,i,entries,ref)
            if ea is not None and lo <= ea < hi and not fence_seen: return True
    return False

def _wfi_timer(log):
    entries=_trace(log)
    if any(e["inst"]==0x10500073 for e in entries) or re.search(r"^\s*wfi\s*$",log,re.I|re.M): return True
    # Interrupt-cause diff or nonzero mip in REF dump.
    for d in _diffs(log):
        if d["reg"].lower() in ("mcause","scause") and ((d["right"]>>63) or (d["wrong"]>>63)): return True
    m=re.search(r"\bmip:\s*0x([0-9a-f]+)",log,re.I)
    return bool(m and int(m.group(1),16))

def classify(log_text,name="",source_text=""):
    hits=[]; cbo=bool(CBO_INVAL_SYNC.search(log_text)); overlap=store_load_overlap(log_text)
    entries=_trace(log_text); diffs=_diffs(log_text)
    if cbo: hits.append("artifact:cbo-inval-goldenmem-sync")
    if _smc_without_fencei(log_text): hits.append("artifact:smc-no-fencei")
    if a5_in_differing_value(log_text) and not overlap and not cbo:
        # Fill alone with no trace to adjudicate is ambiguous.
        hits.append("artifact:uninitialized-memory" if entries else "unknown:fill-no-trace")
    if _wfi_timer(log_text): hits.append("nondeterminism:wfi-timer")
    if re.search(r"\b(timeout|timed out|no commit|hang)\b",log_text,re.I): hits.append("timeout")
    if overlap and not cbo: hits.append("promising:store-load-overlap")
    if diffs: hits.append("promising:diff")
    elif re.search(r"(register|reg|csr|pc)\s*(mismatch|diff)",log_text,re.I): hits.append("promising:mismatch")
    if re.search(r"ABORT at pc",log_text): hits.append("promising:abort")
    kinds={h.split(":")[0] for h in hits}
    if "artifact" in kinds: verdict="artifact-likely"
    elif "timeout" in kinds or "nondeterminism" in kinds: verdict="nondeterminism/timeout"
    elif "unknown" in kinds: verdict="unknown"
    elif "promising" in kinds: verdict="promising"
    else: verdict="unknown"
    return {"file":name,"verdict":verdict,"rules":hits}

if __name__=="__main__":
    for p in sys.argv[1:]:
        path=pathlib.Path(p); print(json.dumps(classify(path.read_text(errors="ignore"),path.name)))
