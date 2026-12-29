"""Synthetic-oracle tests for D4: reducer, oracle, reproduce, ingest."""
import pathlib
import subprocess
import tempfile

from sift.ingest import category_of, ingest, signature, summarize
from sift.oracle import RunResult, XiangShanOracle
from sift.reduce import Reducer, partition
from sift.reproduce import DirtyRepoError, collect_metadata, precheck

ASM = """.section .text
.globl _start
_start:
  li a1, 0x80001000
  nop
  nop
  sd x5, 62(a1)
  nop
  ld x6, 56(a1)
  nop
  nop
done_test:
  li a0, 0
  .4byte 0x0005006b
trap_handler:
  mret
.section .data
scratch:
  .8byte 0xa5a5a5a55a5a5a5a
"""

LOG = ("x6 different at pc = 0x80000010, right = 0x0000000000000001, "
       "wrong = 0x0000000000000002\nABORT at pc 0x80000010\n")


class FakeOracle:
    """Interesting iff the sd+ld pair survives; wrong signature if only
    the ld survives (different reg), pass otherwise."""

    def __init__(self):
        self.calls = 0

    def run(self, asm_text, timeout=None):
        self.calls += 1
        if "sd x5" in asm_text and "ld x6" in asm_text:
            log = LOG
        elif "ld x6" in asm_text:
            log = LOG.replace("x6 different", "x7 different")
        else:
            log = "HIT GOOD TRAP\n"
        return RunResult(passed="HIT GOOD TRAP" in log,
                         signature=signature(log), verdict="promising",
                         log_text=log, returncode=0)


def test_partition_protects_labels_handler_data():
    lines, removable = partition(ASM)
    rem = [lines[i].strip() for i in removable]
    assert "li a0, 0" not in rem          # done_test epilogue
    assert "mret" not in rem              # trap handler
    assert not any(".8byte" in r for r in rem)
    assert "sd x5, 62(a1)" in rem and "ld x6, 56(a1)" in rem


def test_ddmin_keeps_only_signature_pair():
    target = signature(LOG)["key"]
    r = Reducer(FakeOracle(), target, max_runs=100).reduce(ASM)
    assert "sd x5, 62(a1)" in r["asm"] and "ld x6, 56(a1)" in r["asm"]
    assert "nop" not in r["asm"]
    assert "trap_handler:" in r["asm"] and ".8byte" in r["asm"]
    assert r["reduced_units"] == 2
    assert not r["budget_exhausted"]


def test_ddmin_rejects_wrong_signature():
    # ld alone fails with x7 signature: must not be accepted as reduction.
    target = signature(LOG)["key"]
    r = Reducer(FakeOracle(), target, max_runs=100).reduce(ASM)
    assert "sd x5" in r["asm"]


def test_max_runs_budget_returns_best_so_far():
    target = signature(LOG)["key"]
    oracle = FakeOracle()
    r = Reducer(oracle, target, max_runs=3).reduce(ASM)
    assert oracle.calls <= 3
    assert r["budget_exhausted"]
    assert "sd x5" in r["asm"] and "ld x6" in r["asm"]


def test_cache_hits_free():
    target = signature(LOG)["key"]
    red = Reducer(FakeOracle(), target, max_runs=100)
    assert red.interesting(ASM) and red.interesting(ASM)
    assert red.runs == 1 and red.cache_hits == 1


def test_signature_pc_independent():
    a = signature(LOG)
    b = signature(LOG.replace("0x80000010", "0x80009999"))
    assert a["key"] == b["key"]


def test_oracle_commands_mirror_fuzzer():
    o = XiangShanOracle("/x/emu", "/x/ref.so", "/x/t.ld", cycles=45000)
    build = o.build_commands("/tmp/w")
    assert build[0][0] == "clang" and "-mno-relax" in build[0]
    assert build[1][:3] == ["ld.lld", "-T", "/x/t.ld"]
    assert build[2][0] == "llvm-objcopy"
    emu = o.emu_command("/tmp/w")
    assert emu[-6:] == ["-i", "/tmp/w/case.bin", "--diff", "/x/ref.so",
                        "-C", "45000"]


def test_oracle_missing_tool_is_build_error_not_crash():
    o = XiangShanOracle("/nonexistent/emu", "/x/ref.so", "/x/t.ld",
                        clang="/nonexistent/clang", nice=0)
    r = o.run(ASM, timeout=5)
    assert r.build_error and r.interesting_key is None


def test_precheck_expect_key():
    target = signature(LOG)["key"]
    rep = precheck(FakeOracle(), ASM, metadata={"commit": "abc"},
                   expect_key=target)
    assert rep["reproduced"] and rep["metadata"]["commit"] == "abc"
    rep2 = precheck(FakeOracle(), ASM, expect_key="0" * 16)
    assert not rep2["reproduced"]


def test_dirty_repo_rejected_unless_allowed():
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["git", "init", "-q", td], check=True)
        pathlib.Path(td, "f.txt").write_text("x")
        try:
            collect_metadata(repo=td)
            raise AssertionError("dirty repo accepted")
        except DirtyRepoError:
            pass
        meta = collect_metadata(repo=td, allow_dirty=True)
        assert meta["dirty"] and meta["dirty_files"]


def test_ingest_summary_and_category():
    with tempfile.TemporaryDirectory() as td:
        p1 = pathlib.Path(td, "failing_v3_123_4_cross_boundary_lsq.log")
        p2 = pathlib.Path(td, "failing_v3_123_5_cross_boundary_lsq.log")
        p1.write_text(LOG)
        p2.write_text(LOG.replace("0x80000010", "0x80002000"))
        rows, clusters = ingest([p1, p2])
        s = summarize(rows, clusters)
        assert s["findings"] == 2 and s["clusters"] == 1
        assert s["categories"] == {"cross_boundary_lsq": 2}
        assert s["top_clusters"][0]["size"] == 2
    assert category_of("failing_v21_3_rvv_stress.log") == "rvv_stress"
