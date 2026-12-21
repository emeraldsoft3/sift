#!/usr/bin/env python3
"""Score Sift classifier verdicts against Ibrahim's hand labels.

Usage (in repo root, only AFTER all 50 rows are hand-labeled):
    python3 scripts/score_labels.py
    python3 scripts/score_labels.py corpus/labels.csv corpus/verdicts_hidden.csv
    python3 scripts/score_labels.py --json

Inputs
  labels.csv          id,source,log_file,human_label,notes
                      human_label in {artifact, promising, unsure}
  verdicts_hidden.csv id,source,log_file,classifier_verdict,rules
                      classifier_verdict in {artifact-likely, promising,
                      nondeterminism/timeout, unknown}

Scoring
  - Rows labeled `unsure` are reported but excluded from every
    denominator: they are neither agreement nor disagreement.
  - Classifier verdicts other than artifact-likely/promising count as
    disagreement (a conservative miss), never as agreement.
  - Week 1 gate (docs/ROADMAP.md) passes only if ALL hold:
      1. overall agreement >= 90% over scored (non-unsure) rows,
      2. artifact-class agreement >= 90% (of human-artifact rows, the
         classifier also says artifact; skipped if there are none),
      3. zero human-promising rows classified artifact-likely
         (a dismissed real bug is the one unforgivable error).

Exit codes: 0 = gate passes, 1 = gate fails, 2 = input incomplete/invalid
(blank or unknown human_label, id/log_file mismatch between the files).
Nothing is scored when the input is incomplete, so a half-labeled sheet
cannot produce a misleading number.
"""
import argparse
import csv
import json
import sys
from collections import Counter

GATE = 0.90
HUMAN_LABELS = {"artifact", "promising", "unsure"}
# Accept the classifier's spelling in the human column too.
HUMAN_ALIASES = {"artifact-likely": "artifact"}


def normalize_human(raw: str) -> str:
    label = (raw or "").strip().lower()
    return HUMAN_ALIASES.get(label, label)


def normalize_classifier(raw: str) -> str:
    verdict = (raw or "").strip().lower()
    if verdict == "artifact-likely":
        return "artifact"
    if verdict == "promising":
        return "promising"
    return verdict or "unknown"  # nondeterminism/timeout, unknown, ...


def read_csv(path: str, required: set) -> list:
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        return list(reader)


def score(labels: list, verdicts: list) -> dict:
    """Pure scoring over parsed rows. Raises ValueError on bad input."""
    by_id = {}
    for row in verdicts:
        if row["id"] in by_id:
            raise ValueError(f"duplicate id {row['id']} in verdicts file")
        by_id[row["id"]] = row

    seen, unlabeled, invalid, mismatched = set(), [], [], []
    for row in labels:
        if row["id"] in seen:
            raise ValueError(f"duplicate id {row['id']} in labels file")
        seen.add(row["id"])
        label = normalize_human(row.get("human_label", ""))
        if not label:
            unlabeled.append(row["id"])
        elif label not in HUMAN_LABELS:
            invalid.append((row["id"], row.get("human_label", "")))
        verdict = by_id.get(row["id"])
        if verdict is None:
            mismatched.append((row["id"], "no verdict row"))
        elif verdict.get("log_file") != row.get("log_file"):
            mismatched.append((row["id"], "log_file differs between files"))
    extra = sorted(set(by_id) - seen)
    if extra:
        mismatched.append((", ".join(extra), "verdict rows with no label row"))
    if unlabeled or invalid or mismatched:
        problems = []
        if unlabeled:
            problems.append(f"unlabeled ids: {', '.join(unlabeled)}")
        if invalid:
            problems.append("invalid human_label (want artifact/promising/"
                            "unsure): " + ", ".join(
                                f"id {i}={v!r}" for i, v in invalid))
        if mismatched:
            problems.append("label/verdict mismatch: " + ", ".join(
                f"id {i} ({why})" for i, why in mismatched))
        raise ValueError("; ".join(problems))

    confusion = Counter()       # (human, classifier) -> count
    per_source = {}             # source -> [agree, scored]
    disagreements = []
    for row in labels:
        human = normalize_human(row["human_label"])
        verdict_row = by_id[row["id"]]
        classifier = normalize_classifier(verdict_row["classifier_verdict"])
        if human == "unsure":
            confusion[("unsure", classifier)] += 1
            continue
        confusion[(human, classifier)] += 1
        agree = human == classifier
        bucket = per_source.setdefault(row.get("source", "?"), [0, 0])
        bucket[1] += 1
        bucket[0] += agree
        if not agree:
            disagreements.append({
                "id": row["id"],
                "source": row.get("source", ""),
                "log_file": row.get("log_file", ""),
                "human_label": human,
                "classifier_verdict": verdict_row["classifier_verdict"],
                "rules": verdict_row.get("rules", ""),
                "notes": row.get("notes", ""),
                # Human-promising dismissed as artifact: the critical error.
                "critical": human == "promising" and classifier == "artifact",
            })

    scored = sum(n for (h, _), n in confusion.items() if h != "unsure")
    agreed = sum(n for (h, c), n in confusion.items() if h == c)
    human_artifact = sum(n for (h, _), n in confusion.items()
                         if h == "artifact")
    artifact_agreed = confusion[("artifact", "artifact")]
    critical = sum(1 for d in disagreements if d["critical"])
    overall = agreed / scored if scored else None
    artifact_rate = (artifact_agreed / human_artifact
                     if human_artifact else None)
    gate_pass = bool(
        scored
        and overall >= GATE
        and (artifact_rate is None or artifact_rate >= GATE)
        and critical == 0
    )
    return {
        "total_rows": len(labels),
        "unsure": sum(n for (h, _), n in confusion.items() if h == "unsure"),
        "scored": scored,
        "agreed": agreed,
        "overall_agreement": overall,
        "human_artifact": human_artifact,
        "artifact_agreed": artifact_agreed,
        "artifact_agreement": artifact_rate,
        "critical_promising_as_artifact": critical,
        "gate": GATE,
        "gate_pass": gate_pass,
        "confusion": {f"{h} -> {c}": n
                      for (h, c), n in sorted(confusion.items())},
        "per_source": {s: {"agree": a, "scored": n}
                       for s, (a, n) in sorted(per_source.items())},
        "disagreements": disagreements,
    }


def pct(rate) -> str:
    return "n/a" if rate is None else f"{rate:.1%}"


def report(result: dict) -> str:
    lines = [
        f"Rows: {result['total_rows']}  unsure (excluded): "
        f"{result['unsure']}  scored: {result['scored']}",
        f"Overall agreement:  {result['agreed']}/{result['scored']} "
        f"= {pct(result['overall_agreement'])}  (gate >= {pct(result['gate'])})",
        f"Artifact agreement: {result['artifact_agreed']}/"
        f"{result['human_artifact']} = "
        f"{pct(result['artifact_agreement'])}  (gate >= {pct(result['gate'])})",
        f"Critical (human promising -> classifier artifact): "
        f"{result['critical_promising_as_artifact']}  (gate = 0)",
        "",
        "Confusion (human -> classifier):",
    ]
    lines += [f"  {k}: {n}" for k, n in result["confusion"].items()]
    lines += ["", "Per source (agree/scored):"]
    lines += [f"  {s}: {v['agree']}/{v['scored']}"
              for s, v in result["per_source"].items()]
    lines += ["", f"Disagreements: {len(result['disagreements'])}"]
    for d in result["disagreements"]:
        flag = "  <-- CRITICAL" if d["critical"] else ""
        lines.append(
            f"  id {d['id']} [{d['source']}] human={d['human_label']} "
            f"classifier={d['classifier_verdict']} rules={d['rules'] or '-'}"
            f"{flag}")
        lines.append(f"      {d['log_file']}")
        if d["notes"]:
            lines.append(f"      notes: {d['notes']}")
    lines += ["", "GATE: " + ("PASS" if result["gate_pass"] else "FAIL")]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("labels", nargs="?", default="corpus/labels.csv")
    parser.add_argument("verdicts", nargs="?",
                        default="corpus/verdicts_hidden.csv")
    parser.add_argument("--json", action="store_true",
                        help="emit the full result as JSON")
    args = parser.parse_args(argv)
    try:
        labels = read_csv(args.labels,
                          {"id", "source", "log_file", "human_label"})
        verdicts = read_csv(args.verdicts,
                            {"id", "log_file", "classifier_verdict"})
        result = score(labels, verdicts)
    except (OSError, ValueError) as e:
        print(f"not scorable: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else report(result))
    return 0 if result["gate_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
