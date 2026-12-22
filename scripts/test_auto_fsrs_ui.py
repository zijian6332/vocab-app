"""Real Qt queue, storage and Rust optimization on an isolated profile."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from copy import deepcopy
from unittest.mock import patch
from ui_test_support import Sandbox, new_app
from PyQt5.QtCore import QThreadPool
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QMessageBox
import main as m
import storage
import fsrs_optimizer as opt
from fsrs_fixture import history, REFERENCE
import test_v130_ui as fixture

fixture.APP = new_app()


def data(**values):
    return fixture.progress(memory_schema=3, _v142_test_reset=1, review_log=history(), **values)


def settle(w):
    assert QThreadPool.globalInstance().waitForDone(10000)
    fixture.pump()
    assert w.auto_fit.job is None


def run_now(w):
    w.auto_fit.timer.stop()
    w.auto_fit.start()
    settle(w)


with Sandbox(m, "auto-fsrs") as sb:
    suite = fixture.Suite(sb)
    with suite.fixture_scope(), patch.object(QMessageBox, "critical") as errors:
        w = suite.card(data())
        assert w.auto_fit.timer.isActive()
        first = deepcopy(w.study_record)
        assert w.study_engine.scheduler is m.sch.MODEL
        QTest.qWait(1900)
        settle(w)
        rec = sb.read_progress()[opt.KEY]
        assert w.study_record == first and not w.states
        assert rec["status"] == "optimized" and len(rec["parameters"]) == 21
        assert max(abs(a-b) for a,b in zip(REFERENCE, rec["parameters"])) < 1e-5
        assert tuple(rec["parameters"]) == w.study_engine.scheduler.parameters
        w.act("remember")
        assert w.progress["review_log"][-1]["fsrs_plan"]["parameters"] == rec["parameters"]
        assert w.auto_fit.timer.remainingTime() > 80000000
        w.correct()
        assert w.progress["review_log"][-1]["fsrs_plan"]["parameters"] == rec["parameters"]
        assert w.progress[opt.KEY] == rec
        w.undo()
        assert w.progress[opt.KEY] == rec
        saved = deepcopy(w.states)
        w = suite.card(restart=True)
        assert w.states == saved
        assert w.study_engine.scheduler.parameters == tuple(rec["parameters"])
        assert w.study_engine.scheduler.desired_retention == .90
        print("automatic fit / real scheduling / correction / undo / restart OK")

        w = suite.card(data(memory_mode="simple"))
        assert not w.auto_fit.timer.isActive()
        w.open_settings()
        w.memory_chips["fsrs"].click()
        assert w.auto_fit.timer.isActive()
        w.close_settings()
        w.act("remember")
        state = deepcopy(w.states)
        run_now(w)
        assert w.states == state and w.progress[opt.KEY]["status"] == "optimized"
        w.correct()
        assert w.progress["review_log"][-1]["fsrs_plan"] == {"retention":90}
        assert opt.KEY not in w.progress and w.study_engine.scheduler is m.sch.MODEL
        assert opt.KEY not in sb.read_progress()
        print("simple mode / existing due dates / invalidation of corrected training sample OK")

        w = suite.card(data())
        with patch.object(w, "save", side_effect=storage.StorageError("disk")):
            run_now(w)
        assert w.auto_fit.last_error == "StorageError"
        assert opt.KEY not in w.progress and w.study_engine.scheduler is m.sch.MODEL
        with patch.object(opt.Optimizer, "invoke", side_effect=OSError("missing")):
            run_now(w)
        assert w.auto_fit.last_error == "OSError" and opt.KEY not in w.progress
        assert not errors.called
        w.auto_fit.timer.stop()
        w.auto_fit.start()
        log = w.progress["review_log"]
        log[-1] = dict(log[-1], effective=False)
        settle(w)
        assert opt.KEY not in w.progress
        print("disk failure / helper unavailable / stale result OK")

        w = suite.card(data(fsrs_auto=dict(rec, parameters=[1]*20)))
        assert w.study_engine.scheduler is m.sch.MODEL and opt.KEY not in w.progress
        w.auto_fit.start()
        suite.close()
        assert QThreadPool.globalInstance().waitForDone(10000)
        fixture.pump()
        assert opt.KEY not in sb.read_progress()
        print("corrupt weights / close while fitting OK")
    assert not sb.errors, sb.errors
