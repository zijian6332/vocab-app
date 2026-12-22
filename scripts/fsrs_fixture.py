"""Synthetic data matching a clean official Anki 26.11 collection (3bd44804).

100 cards with a day-zero learning step, followed by 300 interday targets.
Reference produced by compute_fsrs_params(..., num_of_relearning_steps=1,
health_check=False), starting from the 21 standard py-fsrs 6.3.0 weights.
"""
from datetime import datetime, timezone
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

REFERENCE = [0.3522109687, 0.3519338369, 0.3522109687, 0.3524472415, 6.5100083351,
             0.7608807087, 3.0102882385, 0.001, 1.7209795713, 0.1457257122, 0.6407452822,
             1.5255088806, 0.0683505759, 0.3420345187, 1.6713176966, 0.6014000177,
             1.8729000092, 0.5590420365, 0.0932413936, 0.078934148, 0.1000000015]


def history(n=100, initial=False):
    first = datetime(2025, 1, 15, 14).timestamp()
    rows = []
    for i in range(n):
        grades = [(i % 3 + 1, 0), (1 if i % 7 == 0 else 3, 1)]
        if not initial:
            grades.insert(1, (2 if i % 11 == 0 else 3, 0))
            grades.extend([(1 if i % 5 == 0 else 3, 4), (1 if i % 8 == 0 else 3, 10 + i % 3)])
        for j, (rating, day) in enumerate(grades):
            stamp = first + i * 60 + day * 86400 + j
            rows.append(dict(word_key=f"testword{i}", review_id=str(stamp), effective=True,
                             answered_at=datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                             scheduler_applied=True, hint_exposure_before_answer=False,
                             scheduler_rating=["", "Again", "Hard", "Good", "Easy"][rating]))
    return sorted(rows, key=lambda r: r["answered_at"])
