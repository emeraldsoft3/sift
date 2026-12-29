"""Clean-upstream pre-check.

One oracle run on the *unreduced* test against a prebuilt upstream emu,
before spending tens of runs reducing a bug that upstream already fixed.
Records enough metadata that a maintainer can tell exactly what ran:
repo URL, commit, dirty flag, config name, emu/NEMU hashes, command.

Sift never builds emu itself and never fetches: the caller supplies a
prebuilt --emu/--ref and, optionally, the repo checkout they came from.
A dirty checkout is rejected unless --allow-dirty, because "clean
upstream" evidence from a modified tree is not clean-upstream evidence.
Note the limit: a still-failing run shows emu and NEMU disagree; it does
not by itself prove which side is wrong. Both hashes are recorded.
"""
import pathlib
import subprocess

from .oracle import sha256_file


class DirtyRepoError(RuntimeError):
    pass


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo)] + list(args),
                       capture_output=True, text=True, timeout=30)
    return r.stdout.strip() if r.returncode == 0 else ""


def collect_metadata(repo=None, emu=None, ref_so=None, config="",
                     allow_dirty=False):
    meta = {"config": config, "allow_dirty": bool(allow_dirty)}
    if repo:
        repo = str(repo)
        status = _git(repo, "status", "--porcelain")
        meta["repo"] = repo
        meta["repo_url"] = (_git(repo, "remote", "get-url", "upstream")
                            or _git(repo, "remote", "get-url", "origin"))
        meta["commit"] = _git(repo, "rev-parse", "HEAD")
        meta["branch"] = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        meta["dirty"] = bool(status)
        meta["dirty_files"] = status.splitlines()[:20]
        if meta["dirty"] and not allow_dirty:
            raise DirtyRepoError(
                f"{repo} is dirty ({len(status.splitlines())} paths); "
                "pass --allow-dirty to run anyway, recorded in the report")
    for key, path in (("emu", emu), ("ref_so", ref_so)):
        if path:
            meta[key] = str(path)
            meta[key + "_sha256"] = (sha256_file(path)
                                     if pathlib.Path(path).exists() else None)
    return meta


def precheck(oracle, asm_text, metadata=None, expect_key=None, timeout=None):
    """Run once; return a report dict. reproduced = same signature key
    as expect_key (or any usable failure signature if expect_key None)."""
    result = oracle.run(asm_text, timeout=timeout)
    key = result.interesting_key
    reproduced = key is not None and (expect_key is None or key == expect_key)
    return {
        "reproduced": reproduced,
        "expect_key": expect_key,
        "signature": result.signature,
        "verdict": result.verdict,
        "passed": result.passed,
        "timed_out": result.timed_out,
        "build_error": result.build_error,
        "returncode": result.returncode,
        "duration_s": result.duration_s,
        "command": result.command,
        "metadata": metadata or {},
    }
