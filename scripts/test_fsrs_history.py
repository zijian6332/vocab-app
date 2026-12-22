"""FSRS training conversion, synthetic logs and fixed clocks only."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import fsrs_history as history
import reviews
from study_queue import StudyQueue


# The fixture is in machine-local winter time. Stored events are UTC, exactly
# as in the desktop log. Keep it away from DST dates so this is portable.
BASE = datetime(2025, 1, 7, 12)
NOW = (BASE + timedelta(days=5)).timestamp()


def row(key, when, rating="Good", **changes):
    event = dict(word_key=key, review_id=f"{key}-{when}", effective=True,
                 scheduler_applied=True, hint_exposure_before_answer=False,
                 scheduler_rating=rating, memory_mode="fsrs",
                 answered_at=when.astimezone(timezone.utc).isoformat())
    event.update(changes)
    return event


class HistoryTests(unittest.TestCase):
    def convert(self, rows, now=NOW):
        before = deepcopy(rows)
        data = history.training_data(rows, now=now)
        self.assertEqual(len(data["items"]), len(data["card_ids"]))
        self.assertEqual(history.sample_count(rows, now=now), len(data["items"]))
        self.assertEqual(history.training_items(rows, now=now), data["items"])
        self.assertEqual(rows, before)
        return data

    def test_local_rollover_with_utc_storage_and_iso_offsets(self):
        day1 = BASE.replace(hour=23, minute=55)
        day2 = day1 + timedelta(minutes=10)
        late = day2.replace(hour=3, minute=59, second=59)
        early = late + timedelta(seconds=2)
        rows = [row("a", day1), row("a", day2, "Again"), row("a", late, "Hard"),
                row("a", early, "Good")]
        rows[0]["answered_at"] = day1.astimezone(timezone(timedelta(hours=-6))).isoformat()
        rows[1]["answered_at"] = rows[1]["answered_at"].replace("+00:00", "Z")
        rows[2]["answered_at"] = late.timestamp()
        expected = {"items": [[[3, 0], [1, 0], [2, 0], [3, 1]]], "card_ids": [1]}
        self.assertEqual(self.convert(rows), expected)
        self.assertEqual(self.convert(rows, early.astimezone()), expected)
        self.assertEqual(self.convert(rows, early.replace(hour=3).timestamp())["items"], [])

    def test_interleaved_books_mode_switch_prefixes_and_anonymous_ids(self):
        rows = [row("private key", BASE, "Again", book_id="old"),
                row("private key", BASE + timedelta(hours=1), "Hard", memory_mode="simple"),
                row("private key", BASE + timedelta(days=1), "Good", book_id="new"),
                row("private key", BASE + timedelta(days=1, minutes=1), "Easy"),
                row("private key", BASE + timedelta(days=4), "Again"),
                row("other", BASE, "Hard"),
                row("other", BASE + timedelta(days=2), "Good")]
        result = self.convert(rows)
        self.assertEqual(result, {
            "items": [[[1, 0], [2, 0], [3, 1]], [[2, 0], [3, 2]],
                      [[1, 0], [2, 0], [3, 1], [4, 0], [1, 3]]],
            "card_ids": [1, 2, 1]})
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(self.convert(rows[::-1])["items"], result["items"])

    def test_invalid_and_legacy_rows_do_not_create_targets(self):
        second = row("a", BASE + timedelta(days=1), "Again")
        rows = [None, {}, row("a", BASE), dict(second, effective=False),
                dict(second, hint_exposure_before_answer=True), dict(second, scheduler_applied=False),
                dict(second, word_key=None), dict(second, review_id=""),
                dict(second, scheduler_rating="wrong"), dict(second, scheduler_rating=[]),
                dict(second, answered_at="2025-01-08"), dict(second, answered_at=True),
                dict(second, answered_at=1e95), dict(second, answered_at="malformed"),
                dict(second, answered_at=NOW + 1)]
        self.assertEqual(self.convert(rows)["items"], [])
        self.assertEqual(self.convert(rows + [second, second])["items"], [[[3, 0], [1, 1]]])

    def test_reset_and_missing_start_or_mid_chain(self):
        rows = [row("a", BASE, "Again", state_before=None),
                row("a", BASE + timedelta(days=1)),
                row("a", BASE + timedelta(days=2), "Hard", state_before=None),
                row("a", BASE + timedelta(days=3), "Good")]
        self.assertEqual(self.convert(rows)["items"], [[[2, 0], [3, 1]]])
        first = row("a", BASE, state_before={"fsrs_card": {"last_review": 123}})
        self.assertEqual(self.convert([first, rows[1]])["items"], [])
        self.assertEqual(self.convert([rows[0], dict(rows[1], state_before=first["state_before"])])["items"], [])

    def test_bound_materialized_history_without_truncating_front(self):
        rows = [row("a", BASE + timedelta(days=i)) for i in range(320)]
        data = self.convert(rows, (BASE + timedelta(days=321)).timestamp())
        self.assertEqual(len(data["items"]), history.MAX_SEQ_LEN - 1)
        self.assertEqual(len(data["items"][-1]), history.MAX_SEQ_LEN)
        self.assertEqual(data["items"][-1][0], [3, 0])

    def test_live_transactions_correction_then_undo(self):
        profile = {"states": {}, "study_records": {"book": {}}, "review_log": []}
        queue = StudyQueue([{"w": "a"}], profile["states"], profile["study_records"]["book"],
                           memory_mode="simple")
        for shift in (0, 600, 87000):
            stamp = BASE.timestamp() + shift
            item = queue.next(stamp)
            request = dict(review_id=item["presentation_id"], presentation_id=item["presentation_id"],
                           expected_state_revision=item["expected_state_revision"], word_key="a",
                           book_id="book", mode="brush", ui_feedback="known",
                           observed_correctness="not_observed", response_source="self_report",
                           content_revision="fixture", hint_exposure_before_answer=False,
                           answered_at=stamp)
            event = reviews.submit_review(profile, queue, item, request, lambda: None)
        log = profile["review_log"]
        self.assertEqual(self.convert(log)["items"], [[[3, 0], [3, 0], [3, 1]]])
        reviews.correct_review(profile, queue, event["review_id"], lambda: None)
        self.assertEqual(self.convert(log)["items"], [[[3, 0], [3, 0], [1, 1]]])
        reviews.undo_review(profile, queue, event["review_id"], lambda: None)
        self.assertEqual(self.convert(log)["items"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
