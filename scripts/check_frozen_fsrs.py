"""Drive the bundled exe via Windows messages; all records stay in .build."""
import ctypes
from ctypes import wintypes
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
EXE = Path(sys.argv[1]).resolve()
VERSION = sys.argv[2] if len(sys.argv) > 2 else '1.5.3'
HAS_STUDY_SETTINGS = tuple(map(int, VERSION.split('.'))) >= (1, 5, 2)
assert EXE.is_file() and (EXE.parent / '_internal' / 'python312.dll').is_file()
test_root = ROOT / '.build' / 'frozen-tests'
test_root.mkdir(exist_ok=True)
profile = Path(tempfile.mkdtemp(prefix='fsrs-', dir=test_root))
progress_path = profile / 'progress.json'
env = dict(os.environ, VOCABAPP_DATA_DIR=str(profile), QT_QPA_PLATFORM='windows',
           PATH=str(Path(os.environ['SystemRoot']) / 'System32'))
user32 = ctypes.WinDLL('user32', use_last_error=True)
callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def wait_for(predicate, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError('Timed out: ' + repr(predicate))


def read():
    try:
        return json.loads(progress_path.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return {}


def window(pid):
    found = []
    target_pids = {pid}
    log_path = profile / 'startup.log'
    if log_path.exists():
        matches = re.findall(r'start version=' + re.escape(VERSION) + r' .*pid=(\d+)',
                             log_path.read_text(encoding='utf-8'))
        if matches:
            target_pids.add(int(matches[-1]))
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        name = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, name, 128)
        if (owner.value in target_pids and user32.IsWindowVisible(hwnd)
                and name.value.startswith('Qt') and name.value.endswith('QWindowIcon')):
            found.append(hwnd)
        return True
    user32.EnumWindows(callback_type(visit), 0)
    return found[0] if found else None


def key(hwnd, code):
    # Wait for Qt to finish initial focus changes before posting native keys.
    time.sleep(0.5)
    scan = user32.MapVirtualKeyW(code, 0) << 16
    assert user32.PostMessageW(hwnd, 0x0100, code, 1 | scan)
    assert user32.PostMessageW(hwnd, 0x0101, code, 0xC0000001 | scan)


process = None
try:
    for mode in ('brush', 'choice'):
        fixture = dict(memory_schema=3, states={}, study_records={},
            book='cet6-all', book_confirmed=True, welcome_done=True, quiz_declined=True,
            study_mode=mode, orders={'cet6-all': {'mode': 'seq', 'seed': 42}},
            _v142_test_reset=1)
        if HAS_STUDY_SETTINGS:
            # Exercise both a 1.5.1 profile and an explicitly configured 1.5.2 profile.
            expected = dict(study_order='mixed', daily_limit=0, retention=90)
            if mode == 'brush':
                fixture['app_version'] = '1.5.1'
            else:
                expected.update(study_order='review_first')
                fixture.update(study_order='review_first', daily_limit=1, retention=94)
        progress_path.write_text(json.dumps(fixture), encoding='utf-8')
        process = subprocess.Popen([str(EXE), '--nottest'], cwd=str(EXE.parent), env=env,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        hwnd = wait_for(lambda: window(process.pid))
        wait_for(lambda: read().get('app_version') == VERSION)
        if HAS_STUDY_SETTINGS:
            initial = read()
            assert all(initial.get(k) == v for k, v in expected.items())
            assert initial.get("fsrs_parameters") is None
        if mode == 'brush':
            key(hwnd, ord('M'))
            wait_for(lambda: read().get('review_log'))
            p = read()
            assert len(p['review_log']) == 1 and p['review_log'][0]['scheduler_rating'] == 'Hard'
            word = p['review_log'][0]['word_key']
            assert p['states'][word]['fsrs_card'] and p['states'][word]['due'] is not None
        else:
            key(hwnd, 0x20)
            wait_for(lambda: read().get('review_log'))
            p = read()
            assert p['review_log'][0]['ui_feedback'] == 'unknown'
            assert p['review_log'][0]['observed_correctness'] == 'not_observed'
            assert p['review_log'][0]['chosen_index'] is None
            assert p['review_log'][0]['scheduler_applied']
            assert p['review_log'][0]['scheduler_rating'] == 'Again'
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        assert process.wait(timeout=10) == 0
        process = None
        print('BUNDLED_EXE', mode, 'real key and save passed', flush=True)
        before = read()
        process = subprocess.Popen([str(EXE), '--nottest'], cwd=str(EXE.parent), env=env,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
        hwnd = wait_for(lambda: window(process.pid))
        wait_for(lambda: read().get('app_version') == VERSION)
        assert read()['states'] == before['states']
        assert read()['review_log'] == before['review_log']
        if HAS_STUDY_SETTINGS:
            restored = read()
            assert all(restored.get(k) == v for k, v in expected.items())
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        assert process.wait(timeout=10) == 0
        process = None
        print('BUNDLED_EXE', mode, 'restart passed', flush=True)
    if tuple(map(int, VERSION.split('.'))) >= (1, 5, 3):
        from fsrs_fixture import history, REFERENCE
        assert (EXE.parent / '_internal' / 'fsrs_fit.exe').is_file()
        for initial in (True, False):
            fixture = dict(memory_schema=3, states={}, study_records={}, review_log=history(initial=initial),
                           book='cet6-all', book_confirmed=True, study_mode='brush', memory_mode='fsrs',
                           quiz_declined=True, welcome_done=True, _v142_test_reset=1)
            progress_path.write_text(json.dumps(fixture), encoding='utf-8')
            process = subprocess.Popen([str(EXE), '--nottest'], cwd=str(EXE.parent), env=env,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            hwnd = wait_for(lambda: window(process.pid))
            wait_for(lambda: read().get('app_version') == VERSION)
            if initial:
                time.sleep(2.5)
                assert 'fsrs_auto' not in read()
            else:
                fit = wait_for(lambda: read().get('fsrs_auto'))
                assert fit['status'] == 'optimized' and fit['samples'] == 300
                assert len(fit['parameters']) == 21
                assert max(abs(x-y) for x,y in zip(fit['parameters'], REFERENCE)) < 1e-5
            assert not read()['states'] and read()['review_log'] == fixture['review_log']
            key(hwnd, ord('M'))
            wait_for(lambda: len(read().get('review_log', [])) > len(fixture['review_log']))
            plan = read()['review_log'][-1]['fsrs_plan']
            assert plan['retention'] == 90
            assert plan.get('parameters') == (None if initial else fit['parameters'])
            user32.PostMessageW(hwnd, 0x0010, 0, 0)
            assert process.wait(timeout=10) == 0
            process = None
            print('BUNDLED_EXE auto FSRS', 'default' if initial else '21 weights', 'passed', flush=True)
    print('Frozen profile:', profile, flush=True)
finally:
    if process is not None and process.poll() is None:
        process.terminate()
        process.wait(timeout=10)
