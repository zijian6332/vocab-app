"""Actual PyQt cards wired to real FSRS, using the existing isolated UI fixtures."""
import os
import sys
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
if os.environ.get('FSRS_NATIVE'):
    os.environ['QT_QPA_PLATFORM'] = 'windows'
else:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from ui_test_support import new_app, Sandbox
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QMessageBox, QApplication
QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
import main as m
if os.environ.get('FSRS_NATIVE') and '--native' not in sys.argv:
    sys.argv.append('--native')
import test_v130_ui as fixture
import keybindings as keys
import storage

app = new_app()
fixture.APP = app
checks = 0


def check(value, message):
    global checks
    assert value, message
    checks += 1


def data(mode='brush'):
    return fixture.progress(memory_schema=3, study_mode=mode, _v142_test_reset=1)


with Sandbox(m, 'fsrs-ui') as sb:
    suite = fixture.Suite(sb)
    with suite.fixture_scope(), patch.object(QMessageBox, 'critical') as error:
        for action, rating in [('forget', 'Again'), ('fuzzy', 'Hard'), ('remember', 'Good')]:
            w = suite.card(data())
            key = w.queue[w.qi]['w']['w']
            button = {'forget': w.btn_forget, 'fuzzy': w.btn_fuzzy, 'remember': w.btn_remember}[action]
            QTest.mouseClick(button, Qt.LeftButton)
            check(w.mode == 'back', 'button opens back')
            check(w.progress['review_log'][-1]['scheduler_rating'] == rating, 'real button rating')
            check(w.states[key]['due'] is not None, 'all answers have a due date')
            count = len(w.progress['review_log'])
            w.act(action)
            check(len(w.progress['review_log']) == count, 'back prevents duplicate')
            if action != 'forget':
                QTest.keyClick(w.btn_min, Qt.Key_Space)
                check(w.progress['review_log'][-1]['scheduler_rating'] == 'Again', 'correction schedules retry')
                check(w.progress['review_log'][-1]['ui_feedback'] == 'unknown', 'correction logged')
                check(sum(e['effective'] for e in w.progress['review_log']) == 1, 'one effective correction')
            w.undo()
            check(key not in w.states, 'undo restores unanswered state')
            check(w.mode == 'front' and w.queue[w.qi]['w']['w'] == key, 'undo restores original card')
            check(not any(e['effective'] for e in w.progress['review_log']), 'undo does not resurrect success')
            check(sb.read_progress()['states'] == w.states, 'disk equals memory')

        w = suite.card(data())
        key = w.queue[w.qi]['w']['w']
        with patch.object(w, 'save', side_effect=storage.StorageError('injected')):
            w.act('fuzzy')
        check(w.mode == 'front' and key not in w.states, 'failed save restores front')
        check(not w.progress['review_log'], 'failed save no event')
        check(error.call_count == 1, 'failure surfaced once')
        error.reset_mock()
        QTest.keyClick(w.btn_fuzzy, Qt.Key_M)
        check(w.progress['review_log'][-1]['scheduler_rating'] == 'Hard', 'M key real Hard')
        before = deepcopy(w.progress)
        with patch.object(w, 'save', side_effect=storage.StorageError('injected correction')):
            w.correct()
        check(w.progress['states'] == before['states'] and w.progress['review_log'] == before['review_log'],
              'failed correction restores original effective Hard')
        check(w.mode == 'back', 'failed correction retains back')
        error.reset_mock()

        w = suite.card(data())
        key = w.queue[w.qi]['w']['w']
        w.open_settings()
        app.processEvents()
        check(w.study_mode_chips['brush'].y() < w.memory_chips['simple'].y()
              < next(iter(w.school_chips.values())).y(), 'memory options follow study mode')
        check(not hasattr(w, 'memory_hint'), 'no extra description under memory options')
        w.memory_chips['simple'].click()
        w.close_settings()
        check(w.study_engine.memory_mode == 'simple', 'mode applies to current question')
        w.act('remember')
        state = deepcopy(w.states[key])
        check(state['simple_level'] == 1 and '10 分钟后' in w.study_status.text(), 'simple interval shown')
        suite.close()
        w = suite.card(restart=True)
        check(w.study_engine.memory_mode == 'simple', 'mode survives restart')
        w.open_settings()
        with patch.object(w, 'save', side_effect=storage.StorageError('injected')):
            w.memory_chips['fsrs'].click()
        check(w.study_engine.memory_mode == 'simple', 'failed preference save rolls back')
        error.reset_mock()
        w.memory_chips['fsrs'].click()
        check(w.study_engine.memory_mode == 'fsrs' and w.states[key] == state,
              'switch preserves existing due date and both histories')
        w.close_settings()

        for result in ('right', 'wrong', 'unknown'):
            w = suite.card(data('choice'))
            correct = w.choice_question['correct']
            chosen = correct if result == 'right' else (correct + 1) % 4 if result == 'wrong' else -1
            QTest.keyClick(w.btn_min, Qt.Key_M)
            check(not w.progress['review_log'] and w.mode == 'choice', 'choice ignores M')
            w._study_answer(chosen)
            event = w.progress['review_log'][-1]
            check(event['ui_feedback'] == ('known' if result == 'right' else 'unknown'), 'choice two outcomes')
            check(w.choice_hint.text() == ('认识' if result == 'right' else '不认识'), 'choice feedback')
            check(event['observed_correctness'] == {'right': 'correct', 'wrong': 'incorrect', 'unknown': 'not_observed'}[result],
                  'preserves objective observation')
            check(event['chosen_index'] is None if result == 'unknown' else event['chosen_index'] == chosen, 'choice index')
            check(w.choice_locked, 'choice locks')
            w._study_answer(chosen)
            check(len(w.progress['review_log']) == 1, 'choice no double submit')

        w = suite.card(data())
        key = w.queue[w.qi]['w']['w']
        before = deepcopy(w.progress)
        w.open_catalog(w.book_id)
        check(w.progress['review_log'] == before['review_log'] and w.states == before['states'], 'catalog read only')
        row = next(row for row in w.catalog.model.entries if row['w'] == key)
        check(m.entry_meaning(row) == '完成当前卡片后可查看释义', 'catalog cannot expose unanswered core meaning')
        check(m.entry_meaning(w.queue[w.qi]['w']) != m.entry_meaning(row), 'catalog masking does not modify original card')
        row_index = next(i for i, item in enumerate(w.catalog.model.rows) if item['w'] == key)
        for column in (0, 1):
            tooltip = w.catalog.model.data(w.catalog.model.index(row_index, column), Qt.ToolTipRole)
            check('完成当前卡片后可查看释义' in tooltip, 'catalog tooltip keeps answer hidden')
        suite.close()
        w = suite.card(data())
        w.act('remember')
        w.open_catalog(w.book_id)
        row = next(row for row in w.catalog.model.entries if row['w'] == key)
        check(m.entry_meaning(row) != '完成当前卡片后可查看释义', 'answered meaning can be browsed')
        saved = sb.read_progress()
        suite.close()
        w = suite.card(restart=True)
        check(w.progress['states'] == saved['states'], 'restart keeps FSRS')
        check(w.progress['review_log'] == saved['review_log'], 'restart keeps log')
        check(w.snapshot is None and w.last_action is None, 'restart disables undo')
        check(w.queue[w.qi]['w']['w'] != key, 'future card not shown early')

        for compact in (False, True):
            w = suite.card(data())
            if compact:
                w.toggle_compact()
            w.resize(356 if compact else 520, 196 if compact else 430)
            fixture.pump()
            buttons = [w.btn_forget, w.btn_fuzzy, w.btn_remember]
            check(all(b.isVisible() and b.width() > 0 for b in buttons), 'all buttons visible')
            check(all(b.fontMetrics().horizontalAdvance(b.text()) + 12 < b.width() for b in buttons), 'labels fit')
            check(buttons[0].x() < buttons[1].x() < buttons[2].x(), 'button order')
            shot = sb.shot('fsrs-compact' if compact else 'fsrs-normal')
            check(w.grab().save(shot), 'screenshot saved')
        check(keys.normalize({'remember': 'M'})['remember'] == 'M', 'custom binding preserved')
        check(keys.normalize({'remember': 'M'})['fuzzy'] != 'M', 'missing fuzzy gets free key')
        check(not error.called, 'no unexpected save errors')
        print('Screenshots:', sb.outdir)
        suite.close()
        for invalid in ({'memory_schema': 999}, {'memory_schema': 2, 'states': {'old': {'lv': 2}}}):
            sb.write_progress(invalid)
            before = Path(sb.progress_path).read_bytes()
            try:
                sb.new_card()
                raise AssertionError('unsupported schema should be rejected')
            except storage.StorageError:
                pass
            check(Path(sb.progress_path).read_bytes() == before, 'unsupported schema never overwritten')
    check(not sb.errors, str(sb.errors))
print('FSRS UI:', checks, 'checks passed; platform=', app.platformName())
