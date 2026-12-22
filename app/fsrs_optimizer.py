"""FSRS training and validation using the same Rust optimizer as Anki."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import threading

from fsrs.scheduler import LOWER_BOUNDS_PARAMETERS, UPPER_BOUNDS_PARAMETERS

import fsrs_history
import paths
import scheduler as sch

ENGINE = "fsrs-rs-6.6.2"
MIN_TRAIN = 64
RECHECK_SECONDS = 86400
KEY = "fsrs_auto"


def binary():
    base = Path(paths.resource_root())
    if not paths.is_frozen():
        base = base / ".build" / "fsrs-fit-target" / "release"
    return base / "fsrs_fit.exe"


def _checked_weights(values):
    if not isinstance(values, list) or len(values) != 21:
        raise ValueError("Expected 21 FSRS-6 weights")
    result = []
    for value, lo, hi in zip(values, LOWER_BOUNDS_PARAMETERS, UPPER_BOUNDS_PARAMETERS):
        # Some legal f32 endpoints round just beyond py-fsrs' f64 bound.
        if (type(value) not in (int, float) or not math.isfinite(value)
                or not lo - 1e-6 <= value <= hi + 1e-6):
            raise ValueError("Invalid FSRS weight")
        result.append(min(hi, max(lo, value)))
    return result


def _signature(log, size):
    """Bind a fit to its committed prefix. Corrections reuse the original review ID."""
    digest = hashlib.sha256()
    for event in log[:size]:
        row = [event.get(k) for k in ("review_id", "effective", "word_key", "answered_at",
                                      "scheduler_applied", "scheduler_rating", "hint_exposure_before_answer")]
        digest.update(json.dumps(row, separators=(",", ":")).encode("ascii"))
    return digest.hexdigest()


def valid_record(record, log):
    if not isinstance(record, dict) or record.get("engine") != ENGINE:
        return False
    try:
        size = record["size"]
        if (type(size) is not int or not MIN_TRAIN <= size <= len(log)
                or type(record["inputs"]) is not int or not MIN_TRAIN <= record["inputs"] <= size
                or type(record["checked_at"]) not in (int, float)
                or not math.isfinite(record["checked_at"])
                or record["signature"] != _signature(log, size)):
            return False
        if record["parameters"] is not None:
            _checked_weights(record["parameters"])
        return True
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def model_for(record):
    if not record or record["parameters"] is None:
        return sch.MODEL
    return sch.configured_model(90, _checked_weights(record["parameters"]))


def fit(log, previous, now, invoke):
    """Fit one immutable snapshot. Only the full training path can replace weights."""
    if len(log) < MIN_TRAIN:
        return None
    if previous and previous["size"] == len(log):
        return None
    size = fsrs_history.sample_count(log, now=now)
    if size < MIN_TRAIN or (previous and size <= previous["inputs"]):
        return None
    data = fsrs_history.training_data(log, now=now)
    current = previous["parameters"] if previous else None
    data["parameters"] = current
    result = invoke(data)
    if result.get("engine") != ENGINE:
        raise ValueError("Unexpected optimizer version")
    status = result.get("status")
    if status in ("insufficient", "initial_only"):
        return None
    if status not in ("optimized", "no_gain") or not MIN_TRAIN <= result["samples"] <= size:
        raise ValueError("Training failed or incomplete")
    losses = [result[name] for name in ("before_loss", "default_loss", "after_loss")]
    if any(type(loss) not in (int, float) or not math.isfinite(loss) or loss < 0 for loss in losses):
        raise ValueError("Invalid model evaluation")
    if status == "optimized":
        if losses[2] >= min(losses[:2]):
            raise ValueError("Optimizer did not improve predictions")
        current = _checked_weights(result["parameters"])
    return dict(engine=ENGINE, size=len(log), signature=_signature(log, len(log)),
                checked_at=now, inputs=size, samples=result["samples"], parameters=current,
                status=status, before_loss=losses[0], default_loss=losses[1], after_loss=losses[2])


class Optimizer:
    """Anonymous data over pipes, no profile files or command-line user data."""
    def __init__(self):
        self.cancelled = threading.Event()
        self.process = None

    def cancel(self):
        self.cancelled.set()
        proc = self.process
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def invoke(self, data):
        payload = json.dumps(data, allow_nan=False, separators=(",", ":")).encode("ascii")
        if self.cancelled.is_set():
            raise InterruptedError()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        exe = binary()
        with subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, cwd=exe.parent, creationflags=flags) as proc:
            self.process = proc
            if self.cancelled.is_set():
                self.cancel()
            try:
                out, _ = proc.communicate(payload, timeout=180)
            except subprocess.TimeoutExpired:
                self.cancel()
                proc.communicate()
                raise
            if proc.returncode:
                raise RuntimeError("FSRS optimizer failed")
            return json.loads(out)
