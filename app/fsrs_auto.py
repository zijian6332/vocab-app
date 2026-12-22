"""Only the GUI thread commits an accepted model. Training runs outside the UI."""
import time

from PyQt5.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, pyqtSignal
from fsrs_optimizer import KEY, MIN_TRAIN, RECHECK_SECONDS, Optimizer, fit, model_for, valid_record
import storage


class Job(QRunnable):
    """Cancellable sidecar with no GUI access and no profile files on its command line."""
    def __init__(self, log, previous, done):
        super().__init__()
        self.log, self.previous, self.done = list(log), previous, done
        self.optimizer = Optimizer()

    def cancel(self):
        self.optimizer.cancel()

    def run(self):
        try:
            record = fit(self.log, self.previous, time.time(), self.optimizer.invoke)
            result = (record, None)
        except Exception as exc:
            result = (None, type(exc).__name__)
        if not self.optimizer.cancelled.is_set():
            try:
                self.done.emit(self, result)
            except RuntimeError:
                pass  # The card has already closed.


class AutoFit(QObject):
    completed = pyqtSignal(object, object)

    def __init__(self, card):
        super().__init__(card)
        self.card = card
        p = card.progress
        if KEY in p and not valid_record(p[KEY], p["review_log"]):
            p.pop(KEY)
        self.model = model_for(p.get(KEY))
        self.job = None
        self.dirty = False
        self.last_error = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)
        self.completed.connect(self.finish, Qt.QueuedConnection)

    def stop(self):
        self.timer.stop()
        if self.job is not None:
            self.job.cancel()
            self.job = None
        self.dirty = False

    def request(self):
        p = self.card.progress
        if not self.card._can_act() or p["memory_mode"] != "fsrs":
            self.stop()
            return
        if self.job is not None:
            self.dirty = True
            return
        if len(p["review_log"]) < MIN_TRAIN or self.timer.isActive():
            return
        previous = p.get(KEY)
        if previous and len(p["review_log"]) == previous["size"]:
            return
        # First eligible fit is immediate. Later fits require new examples and
        # at least one day since the previous full evaluation.
        delay = 0
        if previous:
            delay = min(RECHECK_SECONDS, max(0, previous["checked_at"] + RECHECK_SECONDS - time.time()))
        self.timer.start(max(1500, int(delay * 1000)))

    def start(self):
        p = self.card.progress
        if self.job is not None or not self.card._can_act() or p["memory_mode"] != "fsrs":
            return
        self.job = Job(p["review_log"], p.get(KEY), self.completed)
        self.dirty = False
        QThreadPool.globalInstance().start(self.job)

    def _activate(self, record):
        self.model = model_for(record)
        if self.card.study_engine is not None:
            self.card.study_engine.scheduler = self.model

    def save_review(self):
        """An undo or correction can invalidate a previously fitted history."""
        p = self.card.progress
        log = p["review_log"]
        previous = p.get(KEY)
        invalid = (previous and (not log[-1]["effective"] or log[-1].get("supersedes") is not None)
                   and not valid_record(previous, log))
        if invalid:
            p.pop(KEY)
        try:
            self.card.save()
        except Exception:
            if invalid:
                p[KEY] = previous
            raise
        if invalid:
            self._activate(None)
            self.timer.stop()
        self.request()

    def finish(self, job, result):
        if self.job is not job:
            return
        self.job = None
        p = self.card.progress
        if not self.card._can_act() or p["memory_mode"] != "fsrs":
            return
        record, self.last_error = result
        if (record and p.get(KEY) is job.previous
                and valid_record(record, p["review_log"])):
            p[KEY] = record
            try:
                self.card.save()
            except storage.StorageError:
                if job.previous is None:
                    p.pop(KEY)
                else:
                    p[KEY] = job.previous
                self.last_error = "StorageError"
            else:
                self._activate(record)
        if self.last_error:
            self.timer.start(15 * 60 * 1000)
        elif self.dirty:
            self.request()
