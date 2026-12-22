"""Black-box tests for the Windows FSRS adapter. All cards are synthetic."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

EXE = Path(__file__).resolve().parents[2] / ".build/fsrs-fit-target/release/fsrs_fit.exe"
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1].lower().endswith(".exe"):
    EXE = Path(sys.argv.pop(1)).resolve()


def run(payload, *, error=False):
    result = subprocess.run([str(EXE)], input=json.dumps(payload), text=True, capture_output=True, timeout=30)
    assert result.returncode == (2 if error else 0), result.stderr
    response = json.loads(result.stdout)
    assert response["engine"] == "fsrs-rs-6.6.2"
    assert (response["parameters"] is not None) == (response["status"] == "optimized")
    return response


def dataset(count=100):
    items, ids = [], []
    for step in range(3):
        for i in range(count):
            row = [(i % 3 + 1, 0), (1 if i % 7 == 0 else 3, 1),
                   (1 if i % 5 == 0 else 3, 3), (1 if i % 8 == 0 else 3, 6 + i % 3)]
            items.append(row[:step + 2])
            ids.append(i)
    return {"items": items, "card_ids": ids, "parameters": None}


class AdapterTests(unittest.TestCase):
    def test_filtered_counts(self):
        self.assertEqual(run({"items": []})["status"], "insufficient")
        # Sparse rating/interval combinations leave too few viable samples.
        result = run(dataset(25))
        self.assertEqual(result["samples"], 0)
        self.assertEqual(result["status"], "insufficient")

    def test_initialization_only(self):
        samples = [[[3, 0], [3, 1]]] * 100
        self.assertEqual(run({"items": samples})["status"], "initial_only")
        result = run({"items": samples[:25] + [[[3, 0], [3, 1], [1, 3]]] * 25})
        self.assertEqual((result["samples"], result["status"]), (50, "initial_only"))

    def test_full_and_repeat(self):
        data = dataset()
        result = run(data)
        self.assertEqual(result["samples"], 300)
        self.assertEqual(result["status"], "optimized")
        self.assertEqual(len(result["parameters"]), 21)
        self.assertLess(result["after_loss"], result["before_loss"])
        self.assertEqual(result["before_loss"], result["default_loss"])
        data["parameters"] = result["parameters"]
        repeated = run(data)
        self.assertEqual(repeated["status"], "no_gain")

    def test_bad_inputs(self):
        for payload in ({"items": [[]]}, {"items": [[[3, 0], [3, 0]]]},
                        {"items": [[[1, 0], [5, 1]]]}, {"items": [], "card_ids": [1]},
                        {"items": [], "parameters": [1]}):
            self.assertEqual(run(payload, error=True)["status"], "error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
