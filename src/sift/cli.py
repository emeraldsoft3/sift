"""sift CLI: classify, ingest, reproduce (upstream pre-check), reduce."""
import argparse
import json
import pathlib
import sys

from .classify import classify
from .ingest import ingest, summarize, signature


def _paths(args):
    out = []
    for a in args:
        p = pathlib.Path(a)
        out.extend(sorted(p.rglob("*.log")) if p.is_dir() else [p])
    return out


def _oracle_args(s):
    s.add_argument("--emu", required=True, help="prebuilt XiangShan emu")
    s.add_argument("--ref", required=True, help="NEMU interpreter .so")
    s.add_argument("--linker", required=True, help="linker script (t.ld)")
    s.add_argument("--cycles", type=int, default=45000)
    s.add_argument("--timeout", type=float, default=60.0,
                   help="per-run timeout seconds")
    s.add_argument("--repo", help="upstream checkout for metadata/dirty check")
    s.add_argument("--config", default="", help="emu build config name")
    s.add_argument("--allow-dirty", action="store_true")


def _make_oracle(a):
    from .oracle import XiangShanOracle
    return XiangShanOracle(a.emu, a.ref, a.linker, cycles=a.cycles,
                           timeout=a.timeout)


def _metadata(a):
    from .reproduce import collect_metadata
    return collect_metadata(repo=a.repo, emu=a.emu, ref_so=a.ref,
                            config=a.config, allow_dirty=a.allow_dirty)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sift")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("classify", "ingest"):
        s = sub.add_parser(name)
        s.add_argument("paths", nargs="+")
        s.add_argument("--json", action="store_true")
        s.add_argument("--out")
        if name == "ingest":
            s.add_argument("--summary-out")
    s = sub.add_parser("reproduce", help="clean-upstream pre-check, 1 run")
    s.add_argument("case")
    _oracle_args(s)
    s.add_argument("--log", help="original log; expect its signature")
    s.add_argument("--out")
    s = sub.add_parser("reduce", help="block-ddmin, signature-preserving")
    s.add_argument("case")
    _oracle_args(s)
    s.add_argument("--log", help="original log; target signature from it")
    s.add_argument("--max-runs", type=int, default=40)
    s.add_argument("--out", help="reduced .S path (default <case>.min.S)")
    s.add_argument("--report", help="JSON report path")
    a = ap.parse_args(argv)

    try:
        if a.cmd in ("classify", "ingest"):
            paths = _paths(a.paths)
            if a.cmd == "classify":
                rows = [classify(p.read_text(errors="ignore"), p.name)
                        for p in paths]
            else:
                rows, clusters = ingest(paths)
                summary = summarize(rows, clusters)
                print(json.dumps(summary, indent=2, sort_keys=True),
                      file=sys.stderr)
                if a.summary_out:
                    pathlib.Path(a.summary_out).write_text(
                        json.dumps(summary, indent=2, sort_keys=True) + "\n")
            lines = [json.dumps(r, sort_keys=True) for r in rows]
            if a.out:
                pathlib.Path(a.out).write_text("\n".join(lines) + "\n")
            else:
                print("\n".join(lines))
            return 0

        from .reproduce import DirtyRepoError, precheck
        asm = pathlib.Path(a.case).read_text()
        expect_key = None
        if a.log:
            expect_key = signature(
                pathlib.Path(a.log).read_text(errors="ignore"))["key"]
        try:
            meta = _metadata(a)
        except DirtyRepoError as e:
            print(f"sift: {e}", file=sys.stderr)
            return 2
        oracle = _make_oracle(a)

        if a.cmd == "reproduce":
            report = precheck(oracle, asm, metadata=meta,
                              expect_key=expect_key)
            text = json.dumps(report, indent=2, sort_keys=True)
            if a.out:
                pathlib.Path(a.out).write_text(text + "\n")
            print(text)
            if report["build_error"] or report["timed_out"]:
                return 2
            return 0 if report["reproduced"] else 1

        # reduce: upstream pre-check first (1 run), then ddmin.
        from .reduce import Reducer
        report = precheck(oracle, asm, metadata=meta, expect_key=expect_key)
        if not report["reproduced"]:
            print(json.dumps({"precheck": report,
                              "error": "not reproduced on this emu; "
                                       "not reducing"},
                             indent=2, sort_keys=True))
            return 1
        target = report["signature"]["key"]
        reducer = Reducer(oracle, target, max_runs=a.max_runs)
        result = reducer.reduce(asm)
        out = a.out or str(pathlib.Path(a.case).with_suffix(".min.S"))
        pathlib.Path(out).write_text(result.pop("asm"))
        result["precheck"] = report
        result["reduced_path"] = out
        text = json.dumps(result, indent=2, sort_keys=True)
        if a.report:
            pathlib.Path(a.report).write_text(text + "\n")
        print(text)
        return 0
    except OSError as e:
        print(f"sift: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
