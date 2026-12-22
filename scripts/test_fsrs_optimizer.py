"""End-to-end optimizer tests use the actual Rust binary and synthetic histories."""
from copy import deepcopy
import time
import unittest
from unittest.mock import Mock
from fsrs_fixture import REFERENCE, history
import fsrs_optimizer as opt
import scheduler as sch


class OptimizerTests(unittest.TestCase):
    def test_matches_anki_collection(self):
        rows = history()
        before = deepcopy(rows)
        record = opt.fit(rows, None, time.time(), opt.Optimizer().invoke)
        self.assertEqual(rows, before)
        self.assertEqual(record["samples"], 300)
        self.assertLess(record["after_loss"], record["before_loss"])
        self.assertEqual(len(record["parameters"]), 21)
        self.assertLess(max(abs(a-b) for a,b in zip(record["parameters"], REFERENCE)), 1e-5)
        self.assertTrue(opt.valid_record(record, rows))
        self.assertIsNone(opt.fit(rows, record, time.time(), None))
        model = opt.model_for(record)
        self.assertEqual(model.desired_retention, .90)
        def delay(scheduler):
            state, _ = sch.apply_rating(None, sch.Rating.Good, 1000, memory_mode="fsrs", scheduler=scheduler)
            state, _ = sch.apply_rating(state, sch.Rating.Good, 1600, memory_mode="fsrs", scheduler=scheduler)
            return state["due"] - 1600
        self.assertNotEqual(delay(model), delay(sch.MODEL))
        rows[-1]["effective"] = False
        self.assertFalse(opt.valid_record(record, rows))

    def test_not_enough_for_full_training(self):
        invoke = Mock()
        self.assertIsNone(opt.fit(history(21), None, time.time(), invoke))
        invoke.assert_not_called()
        self.assertIsNone(opt.fit(history(initial=True), None, time.time(), opt.Optimizer().invoke))

    def test_keep_better_model(self):
        first = opt.fit(history(), None, time.time(), opt.Optimizer().invoke)
        def no_gain(data):
            self.assertEqual(data["parameters"], first["parameters"])
            return dict(engine=opt.ENGINE, status="no_gain", samples=303, parameters=None,
                        before_loss=.2, default_loss=.3, after_loss=.4)
        next_fit = opt.fit(history(101), first, time.time(), no_gain)
        self.assertEqual(next_fit["parameters"], first["parameters"])

    def test_bad_output_rejected(self):
        result = dict(engine=opt.ENGINE, status="optimized", samples=300, parameters=REFERENCE,
                      before_loss=.4, default_loss=.4, after_loss=.3)
        for changes in ({"engine":"other"}, {"parameters":[1]*20}, {"parameters":[float("nan")]*21},
                        {"after_loss":.41}, {"samples":12}, {"status":"error"}):
            with self.assertRaises(ValueError):
                opt.fit(history(), None, time.time(), lambda _: dict(result, **changes))


if __name__ == "__main__":
    unittest.main(verbosity=2)
