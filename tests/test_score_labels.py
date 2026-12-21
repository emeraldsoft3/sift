"""Synthetic-only tests for scripts/score_labels.py.

Never reads corpus/labels.csv or corpus/verdicts_hidden.csv: the real
verdicts stay hidden until Ibrahim finishes hand-labeling.
"""
import importlib.util
import pathlib

_spec = importlib.util.spec_from_file_location(
    "score_labels",
    pathlib.Path(__file__).parent.parent / "scripts" / "score_labels.py")
score_labels = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(score_labels)
score = score_labels.score


def rows(pairs):
    """pairs: list of (human_label, classifier_verdict) -> (labels, verdicts)"""
    labels, verdicts = [], []
    for i, (human, classifier) in enumerate(pairs, 1):
        labels.append({"id": str(i), "source": "synthetic",
                       "log_file": f"corpus/synthetic/{i}.log",
                       "human_label": human, "notes": ""})
        verdicts.append({"id": str(i),
                         "log_file": f"corpus/synthetic/{i}.log",
                         "classifier_verdict": classifier,
                         "rules": "synthetic:rule"})
    return labels, verdicts


def test_gate_passes_at_90_percent():
    # 9/10 agree, artifact 5/5, no critical -> PASS.
    pairs = ([("artifact", "artifact-likely")] * 5
             + [("promising", "promising")] * 4
             + [("promising", "unknown")])
    r = score(*rows(pairs))
    assert r["overall_agreement"] == 0.9 and r["gate_pass"]


def test_critical_promising_as_artifact_fails_gate():
    # 19/20 = 95% overall, but one real bug dismissed -> FAIL.
    pairs = ([("artifact", "artifact-likely")] * 10
             + [("promising", "promising")] * 9
             + [("promising", "artifact-likely")])
    r = score(*rows(pairs))
    assert r["critical_promising_as_artifact"] == 1 and not r["gate_pass"]
    assert r["disagreements"][0]["critical"]


def test_artifact_class_below_90_fails_gate():
    # Overall 18/20 = 90%, but artifact agreement 8/10 = 80% -> FAIL.
    pairs = ([("artifact", "artifact-likely")] * 8
             + [("artifact", "promising")] * 2
             + [("promising", "promising")] * 10)
    r = score(*rows(pairs))
    assert r["artifact_agreement"] == 0.8 and not r["gate_pass"]


def test_unsure_excluded_from_denominator():
    pairs = [("artifact", "artifact-likely"), ("unsure", "promising"),
             ("unsure", "artifact-likely")]
    r = score(*rows(pairs))
    assert r["scored"] == 1 and r["unsure"] == 2 and r["gate_pass"]


def test_blank_label_is_not_scorable():
    labels, verdicts = rows([("artifact", "artifact-likely"), ("", "promising")])
    try:
        score(labels, verdicts)
    except ValueError as e:
        assert "unlabeled ids: 2" in str(e)
    else:
        raise AssertionError("blank human_label must raise")


def test_invalid_label_and_id_mismatch_are_not_scorable():
    labels, verdicts = rows([("maybe", "promising")])
    try:
        score(labels, verdicts)
    except ValueError as e:
        assert "invalid human_label" in str(e)
    else:
        raise AssertionError("invalid human_label must raise")
    labels, verdicts = rows([("artifact", "artifact-likely")])
    verdicts[0]["log_file"] = "corpus/synthetic/other.log"
    try:
        score(labels, verdicts)
    except ValueError as e:
        assert "log_file differs" in str(e)
    else:
        raise AssertionError("log_file mismatch must raise")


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
