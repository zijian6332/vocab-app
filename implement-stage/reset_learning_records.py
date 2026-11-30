"""One-off user-authorized fresh start; only explicit profile progress files."""
import argparse
import json
from pathlib import Path
import re
from PyQt5.QtCore import QLockFile

parser = argparse.ArgumentParser()
parser.add_argument('--profile', action='append', required=True)
parser.add_argument('--yes', action='store_true')
args = parser.parse_args()
assert args.yes, 'Explicit fresh-start authorization required'
directories = [Path(path).resolve() for path in args.profile]
allowed = re.compile(r'^progress\.json(?:\.bak|\.tmp|\.tmp-[^\\/]+|\.bak\.tmp-[^\\/]+)?$')
locks, candidates, deleted = [], [], []
try:
    for directory in directories:
        if not directory.exists():
            continue
        assert directory.is_dir() and not directory.is_symlink()
        lock = QLockFile(str(directory / 'vocab-app.lock'))
        lock.setStaleLockTime(0)
        assert lock.tryLock(0), f'Profile in use: {directory}'
        locks.append(lock)
        for path in directory.iterdir():
            if allowed.fullmatch(path.name):
                assert path.is_file() and not path.is_symlink() and path.resolve().parent == directory
                candidates.append(path)
    for path in candidates:
        assert path.resolve().parent in directories and allowed.fullmatch(path.name)
        path.unlink()
        deleted.append(str(path))
    report = {'authorization': 'User requested fresh start on 2026-11-30; no migration',
              'profiles': [str(path) for path in directories], 'deleted': deleted,
              'kept': 'word assets, window geometry, unrelated files and DSH profiles'}
    report_path = Path(__file__).with_name('reset-report.json')
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Deleted progress/recovery files:', len(deleted))
    print('Report:', report_path)
finally:
    for lock in reversed(locks):
        lock.unlock()
