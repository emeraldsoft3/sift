"""Oracle interface and the XiangShan emu adapter.

An oracle runs one assembly test and reports whether it still fails, and
*how* it fails (a PC-independent signature, see ingest.signature).
Reduction preserves the signature, not merely "some failure": deleting
instructions shifts every later PC, so a signature containing a PC could
never survive reduction.

The interface is deliberately tiny -- one method -- so another core team
only writes one adapter. No plugin registry until a second adapter exists.
"""
import dataclasses
import hashlib
import pathlib
import subprocess
import tempfile
import time

from .classify import classify
from .ingest import signature


@dataclasses.dataclass
class RunResult:
    passed: bool            # HIT GOOD TRAP, exit 0
    signature: dict         # PC-independent, from ingest.signature
    verdict: str            # classifier verdict on the log
    log_text: str
    returncode: object = None   # int, or None on build error / timeout
    timed_out: bool = False
    build_error: str = ""
    duration_s: float = 0.0
    command: list = dataclasses.field(default_factory=list)

    @property
    def interesting_key(self):
        """Signature key if this run is a usable failure, else None."""
        if self.passed or self.timed_out or self.build_error:
            return None
        if self.signature.get("mismatch_kind") == "none":
            return None
        return self.signature["key"]

    def to_dict(self):
        d = dataclasses.asdict(self)
        d.pop("log_text", None)
        return d


class XiangShanOracle:
    """Build a .S with clang/lld/objcopy and run XiangShan emu vs NEMU.

    Mirrors the bug_hunt fuzzer invocation exactly:
        clang -target riscv64-unknown-elf -march=... -mabi=lp64d -mno-relax -c
        ld.lld -T <linker_script>
        llvm-objcopy -O binary
        emu -i <bin> --diff <ref_so> -C <cycles>
    """

    DEFAULT_MARCH = "rv64imafdc_zba_zbb_zbc_zbs_zicbom_zicboz_zicond_zfh"

    def __init__(self, emu, ref_so, linker_script, cycles=45000,
                 timeout=60.0, march=DEFAULT_MARCH, nice=10, ram_size=None,
                 clang="clang", ld="ld.lld", objcopy="llvm-objcopy"):
        self.emu = str(emu)
        self.ref_so = str(ref_so)
        self.linker_script = str(linker_script)
        self.cycles = int(cycles)
        self.timeout = float(timeout)
        self.march = march
        self.nice = nice
        self.ram_size = ram_size
        self.clang = clang
        self.ld = ld
        self.objcopy = objcopy

    def build_commands(self, workdir):
        w = pathlib.Path(workdir)
        s, o, elf, binp = w / "case.S", w / "case.o", w / "case.elf", w / "case.bin"
        return [
            [self.clang, "-target", "riscv64-unknown-elf",
             f"-march={self.march}", "-mabi=lp64d", "-mno-relax",
             "-c", str(s), "-o", str(o)],
            [self.ld, "-T", self.linker_script, str(o), "-o", str(elf)],
            [self.objcopy, "-O", "binary", str(elf), str(binp)],
        ]

    def emu_command(self, workdir):
        cmd = [self.emu, "-i", str(pathlib.Path(workdir) / "case.bin"),
               "--diff", self.ref_so, "-C", str(self.cycles)]
        if self.ram_size:
            # Smaller simulated RAM can cut emu startup/allocation cost;
            # only valid if the test's addresses fit (the reproducing
            # pre-check before reduction verifies that).
            cmd += ["--ram-size", str(self.ram_size)]
        if self.nice:
            cmd = ["nice", "-n", str(self.nice)] + cmd
        return cmd

    def run(self, asm_text, timeout=None):
        timeout = self.timeout if timeout is None else float(timeout)
        t0 = time.time()
        with tempfile.TemporaryDirectory(prefix="sift-oracle-") as td:
            pathlib.Path(td, "case.S").write_text(asm_text)
            for cmd in self.build_commands(td):
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True,
                                       timeout=timeout)
                except subprocess.TimeoutExpired:
                    return self._result("", None, True, "build timeout",
                                        t0, cmd)
                except OSError as e:
                    return self._result("", None, False, f"{cmd[0]}: {e}",
                                        t0, cmd)
                if r.returncode != 0:
                    return self._result(r.stdout + r.stderr, r.returncode,
                                        False,
                                        f"{cmd[0]} failed: {r.stderr.strip()[:500]}",
                                        t0, cmd)
            cmd = self.emu_command(td)
            try:
                r = subprocess.run(cmd, capture_output=True, text=True,
                                   timeout=timeout)
                log = r.stdout + "\n" + r.stderr
                return self._result(log, r.returncode, False, "", t0, cmd)
            except subprocess.TimeoutExpired as e:
                log = ((e.stdout or b"").decode(errors="ignore")
                       if isinstance(e.stdout, bytes) else (e.stdout or ""))
                return self._result(log, None, True, "", t0, cmd)
            except OSError as e:
                return self._result("", None, False, f"{cmd[0]}: {e}",
                                    t0, cmd)

    def _result(self, log, returncode, timed_out, build_error, t0, cmd):
        return RunResult(
            passed=("HIT GOOD TRAP" in log and returncode == 0),
            signature=signature(log),
            verdict=classify(log)["verdict"],
            log_text=log,
            returncode=returncode,
            timed_out=timed_out,
            build_error=build_error,
            duration_s=round(time.time() - t0, 3),
            command=list(cmd),
        )


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
