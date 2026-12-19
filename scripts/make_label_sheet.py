#!/usr/bin/env python3
"""Build the hand-label sheet from the local corpus sample.

Usage (in repo root):
    python3 scripts/make_label_sheet.py corpus/ corpus/labels.csv corpus/verdicts_hidden.csv

Picks a stratified 50 from the sampled pairs (proportional to each
source's share, evenly spaced within source — deterministic, no RNG).
labels.csv has a blank human_label column and NO classifier verdict, so
labelling stays unbiased; verdicts go to the separate hidden file for
scoring afterwards against the >=90% artifact-agreement gate.
corpus/ is git-ignored; labels stay local.
"""
import csv
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
from sift.classify import classify  # noqa: E402


def main(corpus: str, labels_out: str, verdicts_out: str, n: int = 50):
    root = pathlib.Path(corpus)
    by_source = {}
    for log in sorted(root.rglob("*.log")):
        by_source.setdefault(log.parent.name, []).append(log)
    total = sum(len(v) for v in by_source.values())
    if total == 0:
        raise SystemExit(f"no .log files under {root}")
    picked = []
    for source, logs in sorted(by_source.items()):
        k = max(1, round(n * len(logs) / total))
        step = len(logs) / k
        picked += [(source, logs[int(i * step)]) for i in range(k)]
    picked = picked[:n]
    with open(labels_out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "log_file", "human_label", "notes"])
        for i, (source, log) in enumerate(picked, 1):
            w.writerow([i, source, str(log), "", ""])
    with open(verdicts_out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "log_file", "classifier_verdict", "rules"])
        for i, (source, log) in enumerate(picked, 1):
            r = classify(log.read_text(errors="ignore"), log.name)
            w.writerow([i, source, str(log), r["verdict"], ";".join(r["rules"])])
    print(f"{len(picked)} rows -> {labels_out} (+ hidden {verdicts_out})")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
