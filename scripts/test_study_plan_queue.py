"""V1.5.2 scheduling and daily quotas. No files or user profiles are opened."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import reviews
import scheduler as sch
from study_queue import StudyQueue


NOW = datetime(2026, 12, 22, 15, 0).timestamp()
MIDNIGHT = datetime(2026, 12, 23).timestamp()


def due():
    return sch.apply_rating(None, sch.Rating.Again, NOW - 60, memory_mode="fsrs")[0]


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.progress = {"states": {}, "study_records": {}, "review_log": []}

    def queue(self, words, book="a", order="mixed", limit=0, **kwargs):
        return StudyQueue([{"w": word} for word in words], self.progress["states"],
                          self.progress["study_records"].setdefault(book, {}),
                          memory_mode="fsrs", study_order=order, daily_limit=limit,
                          review_log=self.progress["review_log"], **kwargs)

    def answer(self, queue, now=NOW, feedback="known", save=lambda: None):
        item = queue.next(now)
        book, = [key for key, record in self.progress["study_records"].items()
                 if record is queue.record]
        data = dict(review_id=item["presentation_id"], presentation_id=item["presentation_id"],
                    expected_state_revision=item["expected_state_revision"],
                    word_key=item["w"]["w"], book_id=book, mode="brush",
                    ui_feedback=feedback, content_revision="fixture",
                    observed_correctness="not_observed", response_source="self_report",
                    hint_exposure_before_answer=False, answered_at=now)
        return reviews.submit_review(self.progress, queue, item, data, save)

    def test_orders_keep_relative_shuffle_and_include_legacy_retries(self):
        for order, expected in (("mixed", "axbycz"), ("review_first", "abcxyz"),
                                ("new_first", "xyzabc")):
            with self.subTest(order=order):
                self.progress = {"states": {"a": due(), "b": due(), "c": sch.on_forget(None, NOW)},
                                 "study_records": {"a": {"pending": {"c": 19}}}, "review_log": []}
                queue = self.queue("axbycz", order=order)
                trace = [self.answer(queue)["word_key"] for _ in range(6)]
                self.assertEqual("".join(trace), expected)
                self.assertEqual(queue.new_today(NOW), 3)
                self.assertIsNone(queue.next(NOW))

    def test_mixed_restores_next_turn_across_restart_repeated_next_and_undo(self):
        self.progress["states"] = {"a": due(), "b": due()}
        queue = self.queue("abxy")
        self.answer(queue)
        self.progress = json.loads(json.dumps(self.progress))
        queue = self.queue("abxy")
        current = queue.next(NOW)
        self.assertEqual(current["w"]["w"], "x")
        self.assertEqual(current, queue.next(NOW))
        event = self.answer(queue)
        self.assertEqual(queue.next(NOW)["w"]["w"], "b")
        reviews.undo_review(self.progress, queue, event["review_id"], lambda: None)
        self.assertEqual(queue.next(NOW)["w"]["w"], "x")
        self.assertEqual(queue.new_today(NOW), 0)
        self.answer(queue)
        self.assertEqual(queue.next(NOW)["w"]["w"], "b")

    def test_quota_across_books_keeps_unanswered_and_rolls_at_local_midnight(self):
        queue = self.queue("az", limit=1)
        pending = queue.next(MIDNIGHT - 4)
        queue.record["current"]["extra"] = "keep"
        other = self.queue("bc", book="b", limit=1)
        self.answer(other, MIDNIGHT - 3, "unknown")
        self.assertIsNone(queue.next(MIDNIGHT - 2))
        self.assertTrue(queue.blocked_by_limit(MIDNIGHT - 1))
        self.assertEqual(queue.cursor, 0)
        self.progress = json.loads(json.dumps(self.progress))
        queue = self.queue("az", limit=1)
        self.assertIsNone(queue.next(MIDNIGHT - 1))
        self.assertFalse(queue.limit_reached(MIDNIGHT))
        self.assertEqual(queue.next(MIDNIGHT), pending)
        self.assertEqual(queue.record["current"]["extra"], "keep")
        self.answer(queue, MIDNIGHT)
        self.assertEqual(queue.new_today(MIDNIGHT), 1)
        self.assertIsNone(queue.next(MIDNIGHT))
        queue.daily_limit = 2
        self.assertEqual(queue.next(MIDNIGHT)["w"]["w"], "z")

    def test_limit_does_not_suppress_due_or_pending_or_charge_retries(self):
        self.progress["states"] = {"p": sch.on_forget(None, NOW)}
        queue = self.queue("pab", order="new_first", limit=1)
        self.answer(queue, feedback="unknown")
        self.assertTrue(queue.limit_reached(NOW))
        self.assertEqual(queue.next(NOW)["kind"], "retry")
        self.answer(queue)
        self.assertIsNone(queue.next(NOW + 59))
        self.assertEqual(queue.next(NOW + 60)["kind"], "review")
        self.answer(queue, NOW + 60)
        self.assertEqual(queue.new_today(NOW + 60), 1)
        self.assertIsNone(queue.next(NOW + 60))
        self.assertTrue(queue.blocked_by_limit(NOW + 60))
        queue.excluded.add("b")
        self.assertFalse(queue.blocked_by_limit(NOW + 60))

    def test_cache_correction_consecutive_undo_and_failed_transaction(self):
        queue = self.queue("abc", limit=2)
        self.assertEqual(queue.new_today(NOW), 0)

        def save_fails():
            self.assertEqual(queue.new_today(NOW), 1)
            raise OSError("disk")

        with self.assertRaises(OSError):
            self.answer(queue, save=save_fails)
        self.assertEqual(queue.new_today(NOW), 0)
        one = self.answer(queue)
        two = self.answer(queue)
        self.assertTrue(queue.limit_reached(NOW))
        reviews.correct_review(self.progress, queue, two["review_id"], lambda: None)
        self.assertEqual(queue.new_today(NOW), 2)
        reviews.undo_review(self.progress, queue, two["review_id"], lambda: None)
        self.assertEqual(queue.new_today(NOW), 1)
        reviews.undo_review(self.progress, queue, one["review_id"], lambda: None)
        self.assertEqual(queue.new_today(NOW), 0)

    def test_cache_tolerates_bad_timestamps_and_ignores_duplicates(self):
        queue = self.queue("abc")
        event = self.answer(queue)
        for stamp in ("bad", NOW, None, [], "2026-12-22", 1e99):
            self.progress["review_log"].append(dict(event, answered_at=stamp))
        before = deepcopy(self.progress)
        self.assertEqual(queue.new_today(NOW), 1)
        with patch.object(sch, "_now", wraps=sch._now) as convert:
            self.assertEqual(queue.new_today(NOW + 1), 1)
            convert.assert_called_once_with(NOW + 1)
        self.assertEqual(self.progress, before)

    def test_no_log_standalone_limit_and_day_change(self):
        queue = StudyQueue([{"w": key} for key in "ab"], {}, {}, memory_mode="simple",
                           daily_limit=1)
        queue.answer(queue.next(MIDNIGHT - 1), "known", MIDNIGHT - 1)
        self.assertIsNone(queue.next(MIDNIGHT - 1))
        self.assertEqual(queue.next(MIDNIGHT)["w"]["w"], "b")

    def test_invalid_order_and_limits_are_rejected(self):
        for limit in (-1, 1.2, True, None, "20"):
            with self.assertRaises(ValueError):
                self.queue("abc", limit=limit)
        with self.assertRaises(ValueError):
            self.queue("abc", order="random")


if __name__ == "__main__":
    unittest.main(verbosity=2)
