import argparse,json,pathlib,sys
from .classify import classify
from .ingest import ingest
def _paths(args):
    out=[]
    for a in args:
        p=pathlib.Path(a)
        out.extend(sorted(p.rglob("*.log")) if p.is_dir() else [p])
    return out
def main(argv=None):
    ap=argparse.ArgumentParser(prog="sift"); sub=ap.add_subparsers(dest="cmd",required=True)
    for name in ("classify","ingest"):
        s=sub.add_parser(name); s.add_argument("paths",nargs="+"); s.add_argument("--json",action="store_true"); s.add_argument("--out")
    a=ap.parse_args(argv); paths=_paths(a.paths)
    try:
        if a.cmd=="classify": rows=[classify(p.read_text(errors="ignore"),p.name) for p in paths]
        else:
            rows,clusters=ingest(paths)
            print(json.dumps({"findings":len(rows),"clusters":len(clusters),"cluster_sizes":sorted((len(v) for v in clusters.values()),reverse=True)}),file=sys.stderr)
    except OSError as e:
        print(f"sift: {e}",file=sys.stderr); return 2
    lines=[json.dumps(r,sort_keys=True) for r in rows]
    if a.out: pathlib.Path(a.out).write_text("\n".join(lines)+"\n")
    else: print("\n".join(lines))
    return 0
if __name__=="__main__": raise SystemExit(main())
