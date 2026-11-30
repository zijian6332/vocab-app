"""Fixed clocks; compares adapter to the real pinned library, never user data."""
import sys
import unittest
from pathlib import Path
from datetime import timedelta, timezone
from copy import deepcopy
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import scheduler as sch
from fsrs import Card, Rating, Scheduler


class SchedulerTests(unittest.TestCase):
    def test_real_library_parity_and_restart(self):
        clock = sch.utc(1700000000)
        for initial in (Rating.Good, Rating.Hard):
            state, _ = sch.apply_rating(None, initial, clock)
            expected, _ = Scheduler(enable_fuzzing=False).review_card(
                Card(due=clock), initial, review_datetime=clock)
            for field in ('stability', 'difficulty', 'state', 'step', 'due', 'last_review'):
                self.assertEqual(state['fsrs_card'][field], expected.to_dict()[field])
            for rating in (Rating.Good, Rating.Good, Rating.Again, Rating.Good):
                moment = sch.utc(state['due']) + timedelta(hours=5)
                before = deepcopy(state)
                expected, _ = sch.MODEL.review_card(Card.from_dict(state['fsrs_card']), rating,
                                                   review_datetime=moment)
                state, log = sch.apply_rating(state, rating, moment)
                self.assertEqual(state['fsrs_card'], expected.to_dict())
                self.assertEqual(sch.validate_state(json.loads(json.dumps(state))), state)
                self.assertEqual(before['revision'] + 1, state['revision'])
                self.assertIsNotNone(log)

    def test_new_failure_no_card_and_hard_admission(self):
        state, log = sch.apply_rating(None, Rating.Again, 0)
        self.assertTrue(sch._is_new(state))
        self.assertIsNone(state['due'])
        self.assertIsNone(log)
        fuzzy = sch.on_fuzzy(state, 1)
        self.assertTrue(sch._is_learning(fuzzy))
        self.assertIsNotNone(fuzzy['due'])
        self.assertIsNone(state['fsrs_card'])

    def test_clock_timezone_and_no_tenth_level_retirement(self):
        clock = sch.utc(1700000000)
        self.assertEqual(sch.utc(clock.astimezone(timezone(timedelta(hours=8)))), clock)
        with self.assertRaises(ValueError):
            sch.utc(clock.replace(tzinfo=None))
        state = sch.on_remember(None, clock)
        with self.assertRaises(ValueError):
            sch.on_forget(state, clock - timedelta(seconds=1))
        for _ in range(15):
            state = sch.on_remember(state, state['due'])
        self.assertTrue(sch._is_learning(state))
        self.assertIsNotNone(state['due'])
        state = sch.on_forget(state, state['due'])
        self.assertTrue(sch._is_learning(state))

    def test_different_histories_and_due_filter(self):
        a = sch.on_remember(None, 0)
        b = sch.on_fuzzy(None, 0)
        self.assertNotEqual(a['fsrs_card']['stability'], b['fsrs_card']['stability'])
        words = [{'w': 'a'}, {'w': 'b'}]
        self.assertEqual(sch.review_items(words, {'a': a, 'b': b}, 0), [])
        self.assertEqual(len(sch.review_items(words, {'a': a, 'b': b}, 86400)), 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
