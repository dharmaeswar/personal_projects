import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from run_finetune import run


def test_full_pipeline(tmp_path):
    report = run(seed=0, out_dir=str(tmp_path))
    assert report["gate"]["decision"] in ("SHIP", "HOLD")
    assert report["finetuned"]["accuracy"] > report["base"]["accuracy"]
    assert report["finetuned"]["slices"]["long"] > report["base"]["slices"]["long"]
    assert os.path.exists(os.path.join(str(tmp_path), "finetuning_report.json"))
    assert os.path.exists(os.path.join(str(tmp_path), "finetuning_report.txt"))
    assert os.path.exists(os.path.join(str(tmp_path), "checkpoints", "best.json"))
    with open(os.path.join(str(tmp_path), "finetuning_report.json")) as f:
        saved = json.load(f)
    assert saved["seed"] == 0
