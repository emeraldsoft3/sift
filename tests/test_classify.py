import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
from sift.classify import classify

HARNESS_S = ".section .data\nfill: .8byte 0xa5a5a5a55a5a5a5a\n"

def test_artifact():
    assert classify("Gold: a5a5a5a5 Core: 0000")["verdict"] == "artifact-likely"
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
    assert r["verdict"] == "artifact-likely"
def test_a5_off_mismatch_line_is_not_artifact():
    r = classify("loading data segment a5a5a5a5\nABORT at pc 0x80001000", "f.log")
    assert r["verdict"] == "promising"
def test_timeout_log_only():
    assert classify("timeout: no commit for 10000 cycles", "f.log")["verdict"] == "nondeterminism/timeout"
def test_artifact_beats_promising():
    r = classify("csr mismatch expected 0x5a5a5a5a actual 0x1", "f.log")
    assert r["verdict"] == "artifact-likely"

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
