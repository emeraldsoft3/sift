from sift.classify import classify

HARNESS_S = ".section .data\nfill: .8byte 0xa5a5a5a55a5a5a5a\n"

def test_artifact():
    assert classify("Gold: a5a5a5a5 Core: 0000")["verdict"] == "unknown"
def test_promising():
    assert classify("register mismatch x5")["verdict"] == "promising"
def test_unknown():
    assert classify("nothing")["verdict"] == "unknown"

# Day 3 regression tests: log-only classification.
def test_harness_fill_in_source_is_not_artifact():
    # The Day 2 flaw: a5 fill in .S + real reg mismatch in log.
    r = classify("reg mismatch x5 expected 0x10 gold 0x10 actual 0x11",
                 "f.log", source_text=HARNESS_S)
    assert r["verdict"] == "promising"
def test_a5_differing_value_is_artifact():
    r = classify("reg mismatch x5 expected 0xa5a5a5a5a5a5a5a5 actual 0x0",
                 "f.log", source_text=HARNESS_S)
    assert r["verdict"] == "unknown"
def test_a5_off_mismatch_line_is_not_artifact():
    r = classify("loading data segment a5a5a5a5\nABORT at pc 0x80001000", "f.log")
    assert r["verdict"] == "promising"
def test_timeout_log_only():
    assert classify("timeout: no commit for 10000 cycles", "f.log")["verdict"] == "nondeterminism/timeout"
def test_artifact_beats_promising():
    r = classify("csr mismatch expected 0x5a5a5a5a actual 0x1", "f.log")
    assert r["verdict"] == "unknown"

# LLM-judged gate regression: fill bytes after a same-buffer store.
STORE_A1 = "[28] commit pc 0000000080000480 inst 0175a723 wen 0 dst 14 data ffffffffffffa5a5 idx 002 (26)"
LOAD_A1 = "[31] commit pc 000000008000048c inst 0085ba03 wen 1 dst 20 data 5a67a5b05a5a5a5a idx 003 (68) <--"
DIFF = ("s4 different at pc = 0x800003a0, right = 0xa5a5a5b05a5a5a5a, "
        "wrong = 0x5a67a5b05a5a5a5a\nABORT at pc = 0x800003a0")
def test_fill_after_same_buffer_store_is_promising():
    r = classify(STORE_A1 + "\n" + LOAD_A1 + "\n" + DIFF, "f.log")
    assert r["verdict"] == "promising", r
    assert "artifact:uninitialized-memory" not in r["rules"]
def test_fill_after_other_buffer_store_is_artifact():
    store_a0 = STORE_A1.replace("0175a723", "01752723")  # rs1=a0, not a1
    r = classify(store_a0 + "\n" + LOAD_A1 + "\n" + DIFF, "f.log")
    assert r["verdict"] == "artifact-likely", r
def test_fill_without_commit_trace_is_artifact():
    r = classify(DIFF, "f.log")
    assert r["verdict"] == "unknown", r

# Trace-overlap regression (2026-12-29): the marked (<--) line is a
# handler instruction, not the mismatching load. The load is found by
# destination register + wrong value; overlap is offset-range based.
#   sw s8,93(a1) ; lwu s0,92(a1) -> wrong a5a5a5a5 ; handler addi <--
OVERLAP_LOG = "\n".join([
    "[26] commit pc 0000000080000334 inst 0585aea3 wen 0 dst 29 data 0000000080000320 idx 045",
    "[30] commit pc 0000000080000344 inst 05c5e403 wen 1 dst 08 data 00000000a5a5a5a5 idx 047",
    "[31] commit pc 0000000080000820 inst 00150513 wen 1 dst 10 data 0000000000000001 idx 048 <--",
    "s0 different at pc = 0x80000384, right = 0x8e6826a5, wrong = 0xa5a5a5a5",
    "ABORT at pc = 0x80000384",
])
def test_overlap_despite_handler_marker_is_promising():
    r = classify(OVERLAP_LOG, "f.log")
    assert r["verdict"] == "promising", r
    assert "promising:store-load-overlap" in r["rules"], r
    assert "artifact:uninitialized-memory" not in r["rules"], r
def test_non_overlapping_store_is_artifact():
    # sw s8,200(a1): same base, disjoint offset range.
    r = classify(OVERLAP_LOG.replace("0585aea3", "0d85a423"), "f.log")
    assert r["verdict"] == "artifact-likely", r
    assert "promising:store-load-overlap" not in r["rules"], r
def test_base_rewrite_between_store_and_load_is_artifact():
    # addi a1,a1,100 between store and load: buffer may have moved.
    log = OVERLAP_LOG.replace(
        "[30] commit",
        "[28] commit pc 0000000080000340 inst 06458593 wen 1 dst 11 "
        "data 0000000080001000 idx 046\n[30] commit")
    r = classify(log, "f.log")
    assert r["verdict"] == "artifact-likely", r
def test_cbo_inval_sync_is_artifact_despite_overlap():
    log = ("INFO: Sync GoldenMem using refill Data from DUT "
           "(Because of CBO.INVAL):\n" + OVERLAP_LOG)
    r = classify(log, "f.log")
    assert r["verdict"] == "artifact-likely", r
    assert "artifact:cbo-inval-goldenmem-sync" in r["rules"], r




# Neon D1 regressions
def test_nondeterminism_beats_abort():
    assert classify("wfi\nABORT at pc 0x8000")["verdict"]=="nondeterminism/timeout"
def test_filename_never_scanned():
    r=classify("mcause different at pc = 0x8000, right = 0x6, wrong = 0x7\nmip: 0x0","x_timer_interrupt_jitter.log")
    assert "nondeterminism:wfi-timer" not in r["rules"]
def test_fencei_text_not_artifact():
    assert classify("fence.i\nregister mismatch")["verdict"]=="promising"
def test_fill_no_trace_unknown():
    r=classify("s0 different at pc = 0x8000, right = 0x1, wrong = 0xa5a5a5a5")
    assert r["verdict"]=="unknown",r
def test_last_writer_alu_blocks_overlap():
    # earlier load matches wrong, later ALU writes s0: not load mismatch
    log=OVERLAP_LOG.replace("[31] commit pc 0000000080000820 inst 00150513 wen 1 dst 10",
                            "[31] commit pc 0000000080000820 inst 00140413 wen 1 dst 08")
    assert "promising:store-load-overlap" not in classify(log)["rules"]

def test_decode_rvc_and_amo():
    from sift.classify import _decode_access
    assert _decode_access(0xC004)[0]=="store"  # c.swsp-ish encoding smoke
    assert _decode_access(0x00B5A52F)[0]=="amo"  # amoadd.w a0,a1,(a1) shape
def test_effective_address_aliasing():
    # sd a2,-1(a1); lhu a7,6(t1); REF a1=0x80002000 t1=0x80001ff9 => overlap
    log="""[28] commit pc 0000000080000300 inst fec5bfa3 wen 0 dst 12 data 0000000000000001 idx 1
[31] commit pc 0000000080000304 inst 00635583 wen 1 dst 17 data 000000000000a5a5 idx 2
==============  REF Regs  ==============
  a1: 0x0000000080002000   t1: 0x0000000080001ff9
a7 different at pc = 0x80000304, right = 0x4500, wrong = 0xa5a5
ABORT at pc = 0x80000304"""
    r=classify(log); assert "promising:store-load-overlap" in r["rules"],r
if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn(); print(f"PASS {name}")
        except AssertionError as e:
            failed += 1; print(f"FAIL {name}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    raise SystemExit(1 if failed else 0)
