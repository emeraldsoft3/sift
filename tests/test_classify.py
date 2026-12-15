import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))
from sift.classify import classify

def test_artifact():
    assert classify("Gold: a5a5a5a5 Core: 0000")["verdict"] == "artifact-likely"
def test_promising():
    assert classify("register mismatch x5")["verdict"] == "promising"
def test_unknown():
    assert classify("nothing")["verdict"] == "unknown"
