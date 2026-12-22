"""Check the simplified desktop settings and migration from the earlier 1.5.2 build."""
import os
from copy import deepcopy
from unittest.mock import patch
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from ui_test_support import Sandbox, new_app
from PyQt5.QtWidgets import QLabel, QPushButton, QMessageBox, QSpinBox
import main as m
import test_v130_ui as fixture
import storage

fixture.APP = new_app()
with Sandbox(m, "study-plan") as sb:
    suite = fixture.Suite(sb)
    with suite.fixture_scope(), patch.object(QMessageBox, "critical") as errors:
        weights = list(m.sch.MODEL.parameters)
        weights[0] *= 1.25
        state = m.sch.apply_rating(None, m.sch.Rating.Good, suite.clock(), memory_mode="fsrs")[0]
        data = fixture.progress(memory_schema=3, _v142_test_reset=1, retention=97, daily_limit=1,
                                fsrs_parameters=weights, study_order="review_first",
                                states={"hotel": deepcopy(state)})
        w = suite.card(data)
        assert w.states["hotel"] == state
        assert all(w.progress[k] == v for k, v in m.study_plan.FIXED.items())
        assert w.study_engine.scheduler is m.sch.MODEL and w.study_engine.daily_limit == 0
        assert w.study_engine.study_order == "review_first"
        w.open_settings()
        fixture.pump()
        texts = " ".join(widget.text() + widget.toolTip() for cls in (QLabel, QPushButton)
                         for widget in w.settings_body.findChildren(cls))
        assert not any(term in texts for term in ("优化个人参数", "每日新词", "保持率", "有效复习", "今日已学"))
        assert not w.settings_body.findChildren(QSpinBox)
        assert "出题顺序" in texts and "已认识词汇范围" in texts
        w.plan.orders["mixed"].click()
        assert w.study_engine.study_order == "mixed"
        w.settings_page.verticalScrollBar().setValue(w.plan.orders["mixed"].y() - 112)
        fixture.pump()
        assert w.grab().save(sb.shot("settings"))
        with patch.object(w, "save", side_effect=storage.StorageError("failed")):
            w.plan.orders["new_first"].click()
        assert errors.call_count == 1 and w.study_engine.study_order == "mixed"
        errors.reset_mock()
        w.close_settings()
        for _ in range(2):
            assert w.mode == "front" and w.study_status.text() == "新词"
            w.act("remember")
            assert w.progress["review_log"][-1]["fsrs_plan"] == {"retention": 90}
            w._next()
        saved = deepcopy(w.states)
        w = suite.card(restart=True)
        assert w.states == saved and w.study_engine.study_order == "mixed"
        assert w.study_engine.scheduler is m.sch.MODEL and not w.study_engine.daily_limit
        assert not errors.called
        suite.close()
        print("Simplified settings, upgrade, save, restart passed:", sb.outdir)
    assert not sb.errors, sb.errors
